"""Flatten Bambu Studio system presets for the CLI slicer.

``bambu-studio --load-settings`` does not walk ``inherits`` chains for presets
passed as files, so a bare system preset slices with defaults (0.2 mm layers,
no filament density, wrong plate). Resolving the chain here makes every key the
slicer receives explicit, the same approach as :mod:`prusa_profiles`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get(
    "BAMBU_STUDIO_ROOT", Path.home() / ".local/opt/bambu-studio/squashfs-root"))
BBL = ROOT / "resources/profiles/BBL"

# machine key -> material -> (machine preset, process preset, filament preset)
PRESETS: dict[str, dict[str, tuple[str, str, str]]] = {
    "bambu_p1s": {
        "petg": ("Bambu Lab P1S 0.4 nozzle", "0.12mm Fine @BBL X1C",
                 "Bambu PETG Basic @BBL X1C"),
        "pla": ("Bambu Lab P1S 0.4 nozzle", "0.12mm Fine @BBL X1C",
                "Bambu PLA Basic @BBL P1S 0.4 nozzle"),
    },
    "bambu_p1s_0.2": {
        "pla": ("Bambu Lab P1S 0.2 nozzle", "0.10mm Standard @BBL P1P 0.2 nozzle",
                "Generic PLA @0.2 nozzle"),  # AMS spools report GFL99 (Generic PLA)
    },
}
# P1S ships with the Textured PEI plate; PETG must not go on Cool Plate.
PLATE = {"petg": "Textured PEI Plate", "pla": "Textured PEI Plate"}


def _index(kind: str) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for p in (BBL / kind).glob("*.json"):
        try:
            name = json.loads(p.read_text(encoding="utf-8")).get("name")
        except (OSError, json.JSONDecodeError):
            continue
        if name:
            out[name] = p
    return out


def resolve(kind: str, name: str, index: dict[str, Path] | None = None,
            _seen: tuple[str, ...] = ()) -> dict[str, Any]:
    index = index or _index(kind)
    if name not in index:
        raise KeyError(f"{kind} preset {name!r} not in {BBL / kind}")
    if name in _seen:
        raise ValueError(f"inherits cycle at {name}")
    own = json.loads(index[name].read_text(encoding="utf-8"))
    parent = own.get("inherits")
    data = resolve(kind, parent, index, _seen + (name,)) if parent else {}
    # ``include`` pulls in template presets (the real start/end/layer G-code).
    for inc in own.get("include") or []:
        data.update({k: v for k, v in resolve(kind, inc, index, _seen + (name,)).items()
                     if k not in ("name", "type", "from", "instantiation", "inherits")})
    data.update(own)
    data.pop("include", None)
    return data


def short_start(gcode: str) -> str:
    """Trim the stock P1-series start G-code for quick test prints.

    Keeps bed/nozzle heating, homing (incl. Z on the steel edge), AMS load and
    the purge line. Drops the long 100 mm flush at 250 C, the hard nozzle wipe
    with its cool-to-140 C/reheat cycle and the mech-mode resonance check.
    Bed leveling stays gated by the print command's ``bed_leveling`` flag.
    """
    import re
    # Stock start holds the nozzle at 75 C until the bed is hot; preheat it
    # alongside the bed instead (150 C: warm, but below PLA ooze temperature).
    g = gcode.replace("M104 S75 ;set extruder temp to turn on the HB fan",
                      "M104 S150 ; short start: preheat nozzle with bed. HB fan on")
    g = g.replace("M109 S250 ;set nozzle to common flush temp",
                      "M109 S[nozzle_temperature_initial_layer] ; short start: no hot flush")
    g = g.replace("G1 E50 F200", "G1 E8 F200")
    hard = re.compile(r"\nG1 X60 Y265\nG92 E0\nG1 E-0\.5 F300 ; retrack more.*?(?=\nM221 R)", re.S)
    mech = re.compile(r";===== mech mode fast check=+.*?;===== fmech mode fast check=+\n", re.S)
    g2 = mech.sub(";===== mech mode check skipped (short start)\n", hard.sub("", g))
    if g2 == g or "T[initial_extruder]" not in g2:
        raise ValueError("start G-code layout changed; short_start needs updating")
    return g2


def flat_presets(machine: str, material: str, out_dir: Path,
                 process_overrides: dict[str, Any] | None = None,
                 quick_start: bool = False) -> dict[str, Any]:
    """Write flattened machine/process/filament JSON into ``out_dir``."""
    mname, pname, fname = PRESETS[machine][material]
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for kind, name, extra in (
            ("machine", mname, {}),
            ("process", pname, process_overrides or {}),
            ("filament", fname, {})):
        data = resolve(kind, name)
        data.update(extra)
        data.pop("inherits", None)
        if kind == "machine" and quick_start:
            data["machine_start_gcode"] = short_start(data["machine_start_gcode"])
        if kind != "machine":
            data["from"] = "User"      # flattened, so not a system reference
        if kind != "machine":      # machine keeps its name for compat checks
            data["name"] = f"Franklin {name}"
            data["compatible_printers"] = [mname]
            data["compatible_printers_condition"] = ""
        if kind == "process":
            data["print_settings_id"] = data["name"]
        p = out_dir / f"{kind}.json"
        p.write_text(json.dumps(data, indent=1), encoding="utf-8")
        paths[kind] = p
    return {"paths": paths, "machine": mname, "process": pname, "filament": fname}


def slice_bambu(stl_path: str, machine: str = "bambu_p1s", material: str = "petg", *,
                output: str | None = None,
                process_overrides: dict[str, Any] | None = None,
                quick_start: bool = False) -> dict[str, Any]:
    """Slice to a Bambu ``.gcode.3mf`` (printable from SD card or LAN send)."""
    binary = ROOT / "AppRun"
    stl = Path(stl_path).resolve()
    out = Path(output).resolve() if output else stl.with_name(f"{stl.stem}_{machine}_{material}.gcode.3mf")
    work = out.parent / (out.name.removesuffix(".gcode.3mf").removesuffix(".3mf") + "_presets")
    meta = flat_presets(machine, material, work,
                        {"curr_bed_type": PLATE[material], **(process_overrides or {})},
                        quick_start=quick_start)
    p = meta["paths"]
    command = [str(binary), "--slice", "0",
               "--load-settings", f"{p['machine']};{p['process']}",
               "--load-filaments", str(p["filament"]),
               "--outputdir", str(out.parent), "--export-3mf", out.name, str(stl)]
    if not binary.exists() and not shutil.which("bambu-studio"):
        return {"ok": False, "reason": "Bambu Studio not installed", "would_run": command}
    done = subprocess.run(command, capture_output=True, text=True, timeout=1800,
                          cwd=out.parent)
    result_json = out.parent / "result.json"
    result = json.loads(result_json.read_text()) if result_json.exists() else {}
    return {"ok": done.returncode == 0 and result.get("return_code", 1) == 0,
            "output": str(out), "presets": {k: meta[k] for k in ("machine", "process", "filament")},
            "plate": PLATE[material], "error": result.get("error_string"),
            "stderr": done.stderr[-400:]}


__all__ = ["PRESETS", "flat_presets", "resolve", "slice_bambu"]
