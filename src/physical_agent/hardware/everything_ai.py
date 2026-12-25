"""Franklin Everything: one goal box that chains every sub-Franklin.

A goal in plain language is routed to a cross-domain workflow. Each workflow
is a list of steps, and each step is owned by one sub-Franklin (Nano, Bio,
Classical, FEL, Materials) and calls that sub-Franklin's own code in process.
The answer keeps the steps separate so a reader can see which domain said
what, at what assurance, and where the chain is weakest.

Routing is deterministic on purpose: it works offline, gives the same answer
twice, and never needs a model to decide which physics applies.
"""

from __future__ import annotations

import math
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from . import everything_photo
from .assembly import Assembly, Instance
from .biology import biocompatibility
from .catalogue import CatalogPart
from .editor import EditSession
from .everything import MODULES, _MODELS, _series, _solid, in_module, model_view
from .solids import Transform

_K_B = 1.380649e-23
_WATER_VISCOSITY_37C = 6.9e-4  # Pa·s
_TISSUE_K = 0.5  # W/(m·K)
_BLOOD_RHO, _BLOOD_C, _PERFUSION = 1050.0, 3617.0, 0.01  # kg/m³, J/(kg·K), 1/s
_BODY_C = 37.0

# Specific loss power (W per g of core) and core density (kg/m³). Values are
# mid-range literature figures for screening, not a characterised batch.
_CORES = {
    "iron_oxide": {"density": 5180.0, "slp_w_g": {"magnetic": 100.0, "optical": 5.0}},
    "gold": {"density": 19300.0, "slp_w_g": {"magnetic": 0.0, "optical": 300.0}},
    "silica": {"density": 2200.0, "slp_w_g": {"magnetic": 0.0, "optical": 0.5}},
    "titanium": {"density": 4500.0, "slp_w_g": {"magnetic": 0.0, "optical": 10.0}},
}
_ALIASES = {
    "magnetite": "iron_oxide", "iron oxide": "iron_oxide", "spion": "iron_oxide",
    "fe3o4": "iron_oxide", "au": "gold", "sio2": "silica", "ti": "titanium",
    "stainless": "stainless_316l", "316l": "stainless_316l",
}


def _bio_size_cell(growth: float) -> dict | None:
    """Franklin Bio's growth-law cell, if the Bio module is importable."""

    modules = Path(__file__).resolve().parents[3] / "modules" / "bio"
    if modules.is_dir() and str(modules) not in sys.path:
        sys.path.append(str(modules))
    try:
        from franklin_bio.geometry.cell import size_cell
    except Exception:  # noqa: BLE001 - optional module
        return None
    cell = size_cell(growth).as_dict()
    return {k: cell[k] for k in ("diameter_um", "length_um", "volume_um3") if k in cell}


def _fel(name: str, values: dict) -> dict:
    from ..fel.stdlib import resolve

    return resolve(f"FEL.Bioengineering.{name}").evaluate(values)


# --------------------------------------------------------------------- parse

_UNITS = {"pm": 1e-12, "nm": 1e-9, "um": 1e-6, "µm": 1e-6, "mm": 1e-3}
_TIME = {"s": 1, "sec": 1, "min": 60, "minute": 60, "minutes": 60, "h": 3600,
         "hour": 3600, "hours": 3600, "day": 86400, "days": 86400}


def parse_goal(goal: str) -> dict[str, Any]:
    """Pull the numbers a workflow needs out of a sentence."""

    text = goal.lower()
    found: dict[str, Any] = {}
    if m := re.search(r"([\d.]+)\s*(pm|nm|um|µm|mm)\b", text):
        size = float(m.group(1)) * _UNITS[m.group(2)]
        found["radius_m"] = size / 2 if "diameter" in text or "radius" not in text else size
    if m := re.search(r"([\d.]+)\s*mg\s*/\s*ml", text):
        found["concentration_mg_ml"] = float(m.group(1))
    if m := re.search(r"([\d.]+)\s*(seconds|minutes|minute|hours|hour|days|day|sec|min|s|h)\b", text):
        found["duration_s"] = float(m.group(1)) * _TIME[m.group(2)]
    if "optical" in text or "laser" in text or "photothermal" in text or "light" in text:
        found["drive"] = "optical"
    elif "magnetic" in text or "hyperthermia" in text or "field" in text:
        found["drive"] = "magnetic"
    elif "no heat" in text or "passive" in text:
        found["drive"] = "none"
    for word, key in [*_ALIASES.items(), *((k.replace("_", " "), k) for k in _CORES)]:
        if re.search(rf"\b{re.escape(word)}\b", text):
            found.setdefault("core", key if key in _CORES else None)
    for coat in ("titanium", "peek", "ptfe", "silicone", "polyethylene", "pmma",
                 "alumina", "zirconia", "pla", "stainless_316l", "copper", "nickel"):
        if re.search(rf"\b{coat.replace('_', '.?')}\b", text) and found.get("core") != coat:
            found["coating"] = coat
    if m := re.search(r"coat(?:ed|ing)?\s+(?:in|with)?\s*([a-z0-9_]+)", text):
        found["coating"] = _ALIASES.get(m.group(1), m.group(1))
    return {k: v for k, v in found.items() if v is not None}


# ----------------------------------------------------------------- workflows

def _step(domain: str, title: str, ok: bool | None, detail: str, **data) -> dict:
    return {"domain": domain, "title": title, "ok": ok, "detail": detail, "data": data}


def nanobot_biocompatibility(p: dict[str, Any]) -> dict:
    radius = float(p.get("radius_m", 50e-9))
    core = p.get("core", "iron_oxide")
    coating = p.get("coating", core)
    drive = p.get("drive", "magnetic")
    conc = float(p.get("concentration_mg_ml", 1.0))
    duration = float(p.get("duration_s", 1800.0))
    days = float(p.get("residence_days", 7.0))
    if not 1e-10 <= radius <= 1e-4:
        raise ValueError("Particle radius must be between 0.1 nm and 100 µm.")
    if core not in _CORES:
        raise ValueError(f"Unknown core {core!r}; choose one of {sorted(_CORES)}.")
    props = _CORES[core]
    steps = []

    # 1 · Nano transport: Stokes-Einstein diffusion and where the body sends it.
    diffusivity = _K_B * (_BODY_C + 273.15) / (6 * math.pi * _WATER_VISCOSITY_37C * radius)
    spread = math.sqrt(6 * diffusivity * duration)
    d_nm = 2 * radius * 1e9
    if d_nm < 5.5:
        fate, fate_ok = "cleared by the kidney within hours", True
    elif d_nm <= 200:
        fate, fate_ok = "in the endocytosis window; liver/spleen uptake over days", True
    elif d_nm <= 5000:
        fate, fate_ok = "phagocytosed by macrophages; spleen filtration likely", None
    else:
        fate, fate_ok = "larger than capillary-safe size; embolism risk", False
    steps.append(_step(
        "Nano", "Brownian transport and clearance", fate_ok,
        f"D = {diffusivity:.3g} m²/s, spreads ≈ {spread * 1e6:.3g} µm in "
        f"{duration / 60:g} min; {d_nm:.3g} nm is {fate}.",
        diffusivity_m2_s=diffusivity, spread_m=spread))

    # 2 · Bio: compare with Franklin Bio's own cell.
    # Franklin Bio sizes microbial cells; host tissue cells are ~10 µm.
    cell = _bio_size_cell(1.0)
    microbe_d = (cell or {}).get("diameter_um", 0.9) * 1e-6
    cell_d = 10e-6
    ratio = 2 * radius / cell_d
    steps.append(_step(
        "Bio", "Particle against cell size", ratio < 0.02,
        f"Particle is {ratio:.2%} of a 10 µm host cell and "
        f"{2 * radius / microbe_d:.1%} of a {microbe_d * 1e6:.2g} µm Franklin Bio microbe"
        + ("" if cell else " (Bio module unavailable; default size)")
        + ("; small enough to be internalised." if ratio < 0.02 else
           "; too large for endocytosis, it meets cells from outside."),
        microbe=cell, ratio=ratio))

    # 3 · Nano heating: single particle and collective tissue heating.
    slp = props["slp_w_g"].get(drive, 0.0) if drive != "none" else 0.0
    mass_g = props["density"] * (4 / 3) * math.pi * radius ** 3 * 1e3
    single_rise = slp * mass_g / (4 * math.pi * _TISSUE_K * radius)
    absorbed = slp * conc * 1e3  # W/m³ (mg/mL == kg/m³)
    pennes = _fel("pennes_steady_temperature_rise", {
        "absorbed_w_m3": absorbed, "blood_density_kg_m3": _BLOOD_RHO,
        "blood_specific_heat_j_kgk": _BLOOD_C, "perfusion_s_inv": _PERFUSION,
        "characteristic_length_m": 0.01, "tissue_conductivity_w_mk": _TISSUE_K})
    rise = pennes["value"] if pennes.get("ok") else 0.0
    steps.append(_step(
        "Nano", f"{drive.capitalize()} heating", None,
        f"SLP {slp:g} W/g: one particle warms its surface by {single_rise:.2g} K; "
        f"{conc:g} mg/mL in perfused tissue rises {rise:.3g} K (FEL Pennes, "
        f"{pennes.get('assurance', 'unresolved')}).",
        single_particle_rise_k=single_rise, tissue_rise_k=rise, absorbed_w_m3=absorbed))

    # 4 · Bio safety: thermal dose.
    temperature = _BODY_C + rise
    dose = _fel("thermal_dose_cem43", {"temperature_c": min(max(temperature, 37.0), 57.0),
                                       "duration_s": duration})
    cem = dose["value"] if dose.get("ok") else float("nan")
    dose_ok = cem < 1.0 if drive != "none" else True
    verdict = ("negligible" if cem < 1 else "hyperthermia range" if cem < 240
               else "necrotic in most tissues")
    steps.append(_step(
        "Bio", "Thermal dose (CEM43)", dose_ok,
        f"{temperature:.2f} °C for {duration / 60:g} min gives {cem:.3g} CEM43, {verdict}"
        + (" — intended if this is a hyperthermia therapy." if not dose_ok else "."),
        temperature_c=temperature, cem43=cem))

    # 5 · Materials: ISO 10993 screen of what tissue actually touches.
    surface = biocompatibility(coating, contact="blood" if d_nm < 5000 else "tissue",
                               duration_days=days)
    steps.append(_step(
        "Materials", f"Surface material: {coating}", surface.get("ok"),
        surface.get("detail") or surface.get("reason", ""), rating=surface.get("rating")))

    blocking = [s["title"] for s in steps if s["ok"] is False]
    unsure = [s["title"] for s in steps if s["ok"] is None and s["domain"] != "Nano"]
    verdict = ("Fails screening: " + ", ".join(blocking) if blocking else
               "Passes screening with open questions: " + ", ".join(unsure) if unsure else
               "Passes every screen; next is in-vitro cytotoxicity (ISO 10993-5).")

    temps = [conc * f for f in (0, 0.25, 0.5, 1, 2, 4)]
    charts = [
        _series("Tissue temperature by dose", "Concentration (mg/mL)", "Rise (K)",
                temps, [slp * c * 1e3 / (_BLOOD_RHO * _BLOOD_C * _PERFUSION) for c in temps]),
        _series("Thermal dose over exposure", "Time (min)", "CEM43",
                [duration / 60 * f for f in (0, .25, .5, .75, 1)],
                [_thermal(temperature, duration * f) for f in (0, .25, .5, .75, 1)]),
    ]
    # Display: cell (teal) and particle (gold) on one log-normalised stage.
    stage = 0.13 / cell_d
    particle_r = max(radius * stage, 0.002)
    solids = [_solid("sphere", "#55D8BE", (0, 0, 0), radius_m=cell_d * stage / 2),
              _solid("sphere", "#F9BA69", (cell_d * stage / 2 + particle_r * 1.5, 0, 0),
                     radius_m=particle_r)]
    photo, enlarged = everything_photo.nanobot(radius, cell_d, core, coating != core)
    drawn = "Particle drawn at its true size beside the cell. " if enlarged == 1 else (
        f"Particles at the cell are drawn {enlarged:.2g}× larger than scale, and the one in "
        "front is magnified further. ")
    return {
        "workflow": "nanobot_biocompatibility",
        "title": "Nanobot biocompatibility screen",
        "domains": sorted({s["domain"] for s in steps}),
        "inputs": {"radius_m": radius, "core": core, "coating": coating, "drive": drive,
                   "concentration_mg_ml": conc, "duration_s": duration,
                   "residence_days": days},
        "steps": steps, "verdict": verdict, "ok": not blocking,
        "charts": charts, "scene": _scene("nanobot", "Nanobot and cell", solids),
        "extent_m": cell_d,
        "photo": photo,
        "note": drawn + "Cell interior is illustrative. "
                "Screening only: real nanotoxicity needs in-vitro and in-vivo testing.",
    }


def _thermal(temperature, seconds):
    r = 0.5 if temperature >= 43 else 0.25
    return seconds / 60 * r ** (43 - temperature)


def _scene(key, title, solids):
    part = CatalogPart(id=key, name=title, category="custom",
                       standard="Simulation display", material="Display geometry",
                       solids=solids)
    assembly = Assembly(id=key, name=title, free_standing=True, instances=[
        Instance(instance_id=key, part=part, world_transform=Transform())])
    return EditSession(assembly).scene()


WORKFLOWS: dict[str, tuple[str, tuple[str, ...], Callable[[dict], dict]]] = {
    "nanobot_biocompatibility": (
        "Nanobot biocompatibility screen",
        ("nanobot", "nanoparticle", "nano robot", "biocompat", "toxic", "implant",
         "hyperthermia", "particle"),
        nanobot_biocompatibility),
}


def ask(goal: str, overrides: dict | None = None) -> dict:
    """Route a plain-language goal to a workflow or a single model."""

    text = (goal or "").strip()
    if not text:
        raise ValueError("Describe what to simulate.")
    lower = text.lower()
    scores = {key: sum(word in lower for word in words)
              for key, (_, words, _) in WORKFLOWS.items()}
    best = max(scores, key=scores.get)
    if scores[best]:
        params = {**parse_goal(text), **(overrides or {})}
        result = WORKFLOWS[best][2](params)
        result["goal"] = text
        return result
    for key, (title, domain, _) in _MODELS.items():
        if title.lower() in lower or key.replace("_", " ") in lower:
            view = model_view(key)
            return {"workflow": "model", "model": key, "title": title, "goal": text,
                    "domains": [domain], "steps": [], "verdict": view["note"], "ok": True,
                    **view}
    raise LookupError(
        "No workflow matches that goal yet. Try e.g. 'nanobot biocompatibility, "
        "50 nm iron oxide coated in silicone, magnetic hyperthermia 30 min', or "
        "name a model: " + ", ".join(t for t, _, _ in _MODELS.values()))


#: Franklin modules each workflow draws on (for module-scoped viewers).
WORKFLOW_MODULES: dict[str, tuple[str, ...]] = {
    "nanobot_biocompatibility": ("nano", "bio"),
}


def workflows(module: str | None = None) -> list[dict]:
    return [
        {"id": k, "title": t, "modules": list(WORKFLOW_MODULES.get(k, ()))}
        for k, (t, _, _) in WORKFLOWS.items()
        if in_module([MODULES[m] for m in WORKFLOW_MODULES.get(k, ())], module)
    ]


# ------------------------------------------------- AI Coder pane hand-off
#
# AI Coder's agent runs Franklin Everything through the Franklin MCP server
# (a separate process from Studio). The latest run is written to one small
# file; the Studio pane polls it and draws whatever the agent last ran.

def _store() -> Path:
    import os

    base = os.environ.get("XDG_RUNTIME_DIR") or str(Path.home() / ".cache")
    return Path(base) / "franklin-everything" / "latest.json"


def run(goal: str = "", *, workflow: str | None = None, model: str | None = None,
        value: float | None = None, params: dict | None = None) -> dict:
    """Run a goal, a named workflow, or one model; the same call MCP exposes."""

    if workflow:
        if workflow not in WORKFLOWS:
            raise LookupError(f"Unknown workflow {workflow!r}; have {sorted(WORKFLOWS)}.")
        result = WORKFLOWS[workflow][2]({**parse_goal(goal), **(params or {})})
        result["goal"] = goal or workflow
        return result
    if model:
        if model not in _MODELS:
            raise LookupError(f"Unknown model {model!r}; have {sorted(_MODELS)}.")
        title, domain, _ = _MODELS[model]
        view = model_view(model, value)
        return {"workflow": "model", "model": model, "title": title, "goal": goal or title,
                "domains": [domain], "steps": [], "verdict": view["note"], "ok": True,
                **view}
    return ask(goal, params)


def show(request: dict) -> dict:
    """Run a request and publish it to the Studio pane."""

    import json
    import time

    result = run(**request)
    path = _store()
    path.parent.mkdir(parents=True, exist_ok=True)
    seq = f"{time.time_ns()}"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"seq": seq, "at": time.time(), "request": request}))
    tmp.replace(path)
    return result


@lru_cache(maxsize=1)
def _rerun(request: str) -> dict:
    import json

    return run(**json.loads(request))


def latest(module: str | None = None) -> dict:
    """What the pane should show: recompute the last request (results are cheap).

    With ``module``, a result that does not touch that module is withheld
    (``seq`` is still returned so the pane does not re-poll it as new).
    """

    import json
    import time

    try:
        head = json.loads(_store().read_text())
    except (OSError, ValueError):
        return {"seq": None}
    result = _rerun(json.dumps(head["request"], sort_keys=True))
    fresh = time.time() - head.get("at", 0) < 60
    if not in_module(result.get("domains", ()), module):
        return {"seq": head["seq"], "fresh": fresh, "result": None, "filtered": True}
    return {"seq": head["seq"], "fresh": fresh, "result": result}


def summary(result: dict) -> dict:
    """What the agent needs back; the pane gets geometry and charts."""

    return {k: result.get(k) for k in
            ("workflow", "title", "goal", "domains", "inputs", "steps", "verdict", "ok", "note")
            if k in result}
