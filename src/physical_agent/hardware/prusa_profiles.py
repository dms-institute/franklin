"""Resolve PrusaSlicer vendor presets into one flat config for ``--load``.

PrusaSlicer's CLI ``--printer-profile``/``--material-profile`` silently fall
back to defaults (200 C, 200x200 bed) when a preset is not "installed" in the
datadir, which produced G-code with the wrong machine settings. Flattening the
``inherits`` chains from the vendor bundle ourselves makes the result explicit
and checkable: every key that reaches the slicer is in the emitted .ini.
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

_BUNDLE_CANDIDATES = (
    Path(os.environ.get("PRUSA_VENDOR_INI", "")),
    Path.home() / ".config/PrusaSlicer/vendor/PrusaResearch.ini",
    Path.home() / ".local/opt/prusa-slicer/usr/share/PrusaSlicer/profiles/PrusaResearch.ini",
    Path("/usr/share/PrusaSlicer/profiles/PrusaResearch.ini"),
)

# Franklin machine key -> (printer, print, filament) vendor preset names.
PRESETS: dict[str, dict[str, tuple[str, str, str]]] = {
    "prusa_mk4": {
        "petg": ("Original Prusa MK4 Input Shaper 0.4 nozzle",
                 "0.15mm STRUCTURAL @MK4IS 0.4", "Prusament PETG @PGIS"),
        "pla": ("Original Prusa MK4 Input Shaper 0.4 nozzle",
                "0.15mm STRUCTURAL @MK4IS 0.4", "Prusament PLA @PGIS"),
    },
}


def vendor_bundle() -> Path:
    for p in _BUNDLE_CANDIDATES:
        if str(p) and p.is_file():
            return p
    raise FileNotFoundError("PrusaResearch.ini vendor bundle not found; install PrusaSlicer")


def _load(bundle: Path) -> configparser.RawConfigParser:
    cp = configparser.RawConfigParser(strict=False, interpolation=None, delimiters=("=",))
    cp.optionxform = str  # keep key case
    cp.read(bundle, encoding="utf-8")
    return cp


def resolve(cp: configparser.RawConfigParser, kind: str, name: str,
            _seen: tuple[str, ...] = ()) -> dict[str, str]:
    section = f"{kind}:{name}"
    if section not in cp:
        raise KeyError(f"preset [{section}] not in vendor bundle")
    if section in _seen:
        raise ValueError(f"inherits cycle at {section}")
    own = dict(cp[section])
    out: dict[str, str] = {}
    for parent in [p.strip() for p in own.pop("inherits", "").split(";") if p.strip()]:
        out.update(resolve(cp, kind, parent, _seen + (section,)))
    out.update(own)
    return out


def flat_config(machine: str = "prusa_mk4", material: str = "petg",
                overrides: dict[str, str] | None = None) -> tuple[str, dict[str, str]]:
    """Return (ini_text, meta). ``overrides`` win over every preset."""
    printer, prnt, fil = PRESETS[machine][material]
    cp = _load(vendor_bundle())
    merged: dict[str, str] = {}
    for kind, name in (("printer", printer), ("print", prnt), ("filament", fil)):
        merged.update({k: v for k, v in resolve(cp, kind, name).items()
                       if not k.startswith(("compatible_", "renamed_from"))})
    merged.update({"printer_settings_id": printer, "print_settings_id": prnt,
                   "filament_settings_id": fil})
    merged.update(overrides or {})
    text = "".join(f"{k} = {v}\n" for k, v in sorted(merged.items()))
    return text, {"printer": printer, "print": prnt, "filament": fil,
                  "printer_model": merged.get("printer_model", ""),
                  "bed_shape": merged.get("bed_shape", ""),
                  "temperature": merged.get("temperature", "")}


__all__ = ["PRESETS", "flat_config", "resolve", "vendor_bundle"]
