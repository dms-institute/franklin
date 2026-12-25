"""Read-only model scenes for Studio's physical-scale viewer."""

from __future__ import annotations

import json
import math
from functools import cache
from pathlib import Path

from . import everything_photo
from .assembly import Assembly, Instance
from .catalogue import CatalogPart
from .classical import ClassicalScenario, simulate_classical
from .classical_rotor import RotorScenario, solve_rotor_airflow
from .editor import EditSession
from .solids import Mesh, Solid, Transform

_DATA = Path(__file__).with_name("everything_data")
_TEAL = "#55D8BE"
_BLUE = "#82AAEF"
_GOLD = "#F9BA69"

# The band is the nearest power of ten in metres. Within a band users can
# select examples from any domain at that scale.
_MODELS = {
    "vacuum": ("Vacuum rover", "Classical", -1),
    "rotor": ("Drone hover", "Classical", -1),
    "acoustic": ("Acoustic interface and readout", "Nano", -3),
    "acoustic_matching_layer": ("Acoustic matching layer", "Nano", -3),
    "cell": ("Cell geometry", "Bio", -6),
    "membrane": ("Driven membrane", "Nano", -6),
    "free_diffusion": ("Free tracer diffusion", "Nano", -7),
    "electric": ("Electric heating", "Nano", -8),
    "magnetic": ("Magnetic heating", "Nano", -8),
    "optical": ("Optical heating", "Nano", -8),
    "magnetoelectric": ("Magnetic readout", "Nano", -8),
    "screening": ("Electrolyte screening", "Nano", -8),
    "thermal_pulse": ("Heating and cooldown", "Nano", -8),
    "electronic": ("Electron transmission", "Nano", -8),
    "rc_thermal_noise": ("Thermal readout noise", "Nano", -8),
    "ethane": ("Ethane", "Nano", -10),
}


@cache
def _data(name: str):
    return json.loads((_DATA / f"{name}.json").read_text())


#: Franklin modules a viewer can be scoped to (Studio ``?view=<module>``).
#: Each maps to the model ``domain`` labels it shows.
MODULES: dict[str, str] = {
    "classical": "Classical",
    "bio": "Bio",
    "nano": "Nano",
    "neuro": "Neuro",
    "interface": "Interface",
}


def normalize_module(module: str | None) -> str | None:
    """``None``/``""``/``"everything"`` mean unscoped; otherwise a key of MODULES."""

    if module is None:
        return None
    key = module.strip().lower()
    if key in ("", "everything", "all"):
        return None
    if key not in MODULES:
        raise ValueError(f"Unknown module {module!r}; have everything, {', '.join(MODULES)}.")
    return key


def in_module(domains, module: str | None) -> bool:
    """True when a model/result with these domain labels belongs to ``module``."""

    key = normalize_module(module)
    return key is None or MODULES[key] in set(domains)


def models(module: str | None = None) -> list[dict]:
    return [
        {"id": key, "title": title, "domain": domain, "band": band}
        for key, (title, domain, band) in _MODELS.items()
        if in_module([domain], module)
    ]


def _solid(shape, color, position=(0, 0, 0), rotation=(0, 0, 0), **sizes) -> Solid:
    return Solid(
        shape=shape,
        color_hex=color,
        collides=False,
        **sizes,
        transform=Transform(position_m=position, rotation_euler_xyz_rad=rotation),
    )


def _series(title, x_label, y_label, x, y, other=None) -> dict:
    return {"title": title, "x_label": x_label, "y_label": y_label, "x": x, "y": y, "other": other}


def _convert(values, factor):
    return [value * factor for value in values]


def _wave(result, title) -> dict:
    period_us = 1e6 / result["frequency_hz"]
    time = [period_us * i / 32 for i in range(65)]
    voltage = [
        1e6 * result["voltage_peak_v"] * math.cos(math.tau * t / period_us + result["phase_rad"])
        for t in time
    ]
    return _series(title, "Time (µs)", "Voltage (µV)", time, voltage)


def _nano_charts(key, data):
    result = data.get("results", {})
    if key in ("electric", "magnetic", "optical"):
        heat = result["sphere_temperature_rise"]
        return [
            _series(
                "Steady heating",
                "Radius (nm)",
                "Temperature rise (K)",
                _convert(heat["radius_m"], 1e9),
                heat["temperature_rise_k"],
            )
        ]
    if key.startswith("acoustic"):
        acoustic = next(iter(result.values()))
        chart = {
            "title": "Acoustic power",
            "bars": [
                ["Reflected", acoustic["reflected_power_fraction"]],
                ["Transmitted", acoustic["transmitted_power_fraction"]],
            ],
        }
        if key == "acoustic":
            return [chart, _wave(result["linear_acoustoelectric_readout"], "Acoustic readout")]
        return [chart]
    if key == "magnetoelectric":
        return [_wave(result["linear_magnetoelectric_readout"], "Magnetic readout")]
    if key == "membrane":
        sweep = data["sweep"]
        return [
            _series(
                "Resonance · spatial solve and one-mode model",
                "Frequency (MHz)",
                "Center amplitude (nm)",
                [point["frequency_hz"] / 1e6 for point in sweep],
                [point["center_amplitude_m"] * 1e9 for point in sweep],
                [point["reduced_amplitude_m"] * 1e9 for point in sweep],
            )
        ]
    if key == "ethane":
        return []

    response = next(
        value
        for value in result.values()
        if isinstance(value, dict) and any(isinstance(item, list) for item in value.values())
    )
    if key == "free_diffusion":
        time = _convert(response["time_s"], 1e6)
        return [
            _series(
                "Tracer spread",
                "Time (µs)",
                "RMS radius (nm)",
                time,
                _convert(response["radial_rms_m"], 1e9),
            ),
            _series(
                "Center dilution",
                "Time (µs)",
                "Relative concentration",
                time,
                response["center_to_initial_concentration"],
            ),
        ]
    specs = {
        "screening": (
            "Electrolyte screening",
            "distance_from_surface_m",
            1e9,
            "Distance (nm)",
            "potential_v",
            1e3,
            "Potential (mV)",
        ),
        "thermal_pulse": (
            "Pulse response",
            "time_s",
            1e9,
            "Time (ns)",
            "temperature_rise_k",
            1,
            "Temperature rise (K)",
        ),
        "electronic": (
            "Electron transmission",
            "energy_relative_to_fermi_ev",
            1,
            "Energy (eV)",
            "transmission",
            1,
            "Transmission fraction",
        ),
        "rc_thermal_noise": (
            "Readout noise",
            "sweep_bandwidth_hz",
            1e-3,
            "Bandwidth (kHz)",
            "sweep_noise_rms_v",
            1e6,
            "RMS voltage (µV)",
        ),
    }
    title, x, x_factor, x_label, y, y_factor, y_label = specs[key]
    return [
        _series(
            title,
            x_label,
            y_label,
            _convert(response[x], x_factor),
            _convert(response[y], y_factor),
        )
    ]


def _ethane(data):
    geometry = data["geometry"]
    points = [tuple(coord * 0.07 for coord in atom["position"]) for atom in geometry["atoms"]]
    atoms = [
        _solid(
            "sphere",
            _BLUE if atom["element"] == "C" else "#E2EAF6",
            point,
            radius_m=0.038 if atom["element"] == "C" else 0.025,
        )
        for atom, point in zip(geometry["atoms"], points, strict=True)
    ]
    for bond in geometry["bonds"]:
        start, end = [points[i] for i in bond[:2]]
        dx, dy, dz = (b - a for a, b in zip(start, end, strict=True))
        length = math.hypot(dx, dy, dz)
        center = tuple((a + b) / 2 for a, b in zip(start, end, strict=True))
        angles = (0, math.acos(dz / length), math.atan2(dy, dx))
        atoms.append(_solid("cylinder", "#9DAEC8", center, angles, radius_m=0.011, height_m=length))
    return atoms


def _membrane(geometry):
    xs, ys = geometry["x_m"], geometry["y_m"]
    deflection = geometry["deflection_m"]
    scale = 0.30 / (xs[-1] - xs[0])
    vertices = [
        (
            (x - (xs[0] + xs[-1]) / 2) * scale,
            (y - (ys[0] + ys[-1]) / 2) * scale,
            deflection[j][i] * scale * 100,
        )
        for j, y in enumerate(ys)
        for i, x in enumerate(xs)
    ]
    triangles = []
    for j in range(len(ys) - 1):
        for i in range(len(xs) - 1):
            a = j * len(xs) + i
            b = a + len(xs)
            triangles.extend(((a, a + 1, b), (b, a + 1, b + 1)))
    return _solid("mesh", _TEAL, faceted=Mesh(vertices=vertices, triangles=triangles))


def _nano(key):
    bundle = _data("nano-results")
    data = bundle["cases"][key]
    charts = _nano_charts(key, data)
    extent = data.get("extent_m")
    note = bundle["source"] + " · saved simulation"
    solids = []
    if key == "ethane":
        solids = _ethane(data)
        extent = (
            max(a["position"][0] for a in data["geometry"]["atoms"])
            - min(a["position"][0] for a in data["geometry"]["atoms"])
        ) * 1e-10
        note += f" · C–C distance {data['carbon_bond_angstrom']:.3g} Å"
    elif key == "membrane":
        solids = [_membrane(data["geometry"])]
        extent = data["geometry"]["x_m"][-1] - data["geometry"]["x_m"][0]
        note += " · displacement exaggerated 100×"
    elif key in {
        "electric",
        "magnetic",
        "optical",
        "magnetoelectric",
        "screening",
        "thermal_pulse",
    }:
        solids = [_solid("sphere", _BLUE, radius_m=0.12)]
        note += " · inclusion geometry"
    elif key == "free_diffusion":
        extent = max(data["results"]["free_gaussian_diffusion"]["radial_rms_m"])
        note += " · extent is the final RMS radius in unbounded space"
    elif key in ("electronic", "rc_thermal_noise", "acoustic", "acoustic_matching_layer"):
        note += " · benchmark domain extent"
    return solids, extent, note, charts


def _cell(index):
    samples = _data("bio-cell")
    if not 0 <= index < len(samples) or index != int(index):
        raise ValueError("Select one of the eight computed cell sizes.")
    index = int(index)
    cell = samples[index]
    ratio = 0.13 / cell["diameter_um"]
    radius = cell["diameter_um"] * ratio / 2
    length = max(0, cell["length_um"] * ratio - 2 * radius)
    ends = [-length / 2, length / 2]
    solids = [_solid("sphere", _TEAL, (x, 0, 0), radius_m=radius) for x in ends]
    if length > 0:
        solids.append(
            _solid(
                "cylinder", _TEAL, rotation=(0, math.pi / 2, 0), radius_m=radius, height_m=length
            )
        )
    chart = _series(
        "Cell size by growth rate",
        "Growth rate (1/h)",
        "Length (µm)",
        [sample["growth_rate_per_h"] for sample in samples],
        [sample["length_um"] for sample in samples],
    )
    chart["selected_index"] = index
    note = (
        f"Franklin Bio growth-law geometry · {cell['growth_rate_per_h']:.2f}/h"
        f" · {cell['volume_um3']:.2f} µm³"
    )
    return solids, cell["length_um"] * 1e-6, note, [chart]


def _classical(key, value):
    defaults = _data(key)
    if key == "rotor":
        scenario = RotorScenario.model_validate({**defaults, "mass_kg": value})
        report = solve_rotor_airflow(scenario)
        radius = scenario.diameter_m / 2
        solids = [
            _solid(
                "cylinder",
                _TEAL,
                (radius * 2.4 * x, radius * 2.4 * y, 0),
                radius_m=radius,
                height_m=radius * 0.04,
            )
            for x, y in ((-0.5, -0.5), (-0.5, 0.5), (0.5, -0.5), (0.5, 0.5))
        ]
        chart = {
            "title": "Hover thrust (N)",
            "bars": [
                ["Required", report["thrust_required_n"]],
                ["Available", report["thrust_available_n"]],
            ],
        }
        note = (
            f"Computed hover · {report['induced_velocity_m_s']:.2f} m/s at the rotor disk"
            f" · {report['shaft_power_required_w']:.1f} W shaft power"
        )
        return solids, scenario.diameter_m, note, [chart]
    scenario = ClassicalScenario.model_validate({**defaults, "initial_soc": value})
    report = simulate_classical(scenario)
    trace = report["trace"]
    time = [point["time_s"] for point in trace]
    charts = [
        _series(
            "Airflow",
            "Time (s)",
            "Flow (L/s)",
            time,
            [1e3 * report["airflow"][point["phase_index"]]["flow_m3_s"] for point in trace],
        ),
        _series(
            "Battery temperature",
            "Time (s)",
            "Temperature (°C)",
            time,
            [point["pack_temperature_c"] for point in trace],
        ),
        _series(
            "Battery charge",
            "Time (s)",
            "Charge (%)",
            time,
            [100 * point["soc"] for point in trace],
        ),
    ]
    solids = [
        _solid("box", "#3C5675", size_m=(0.31, 0.23, 0.055)),
        _solid("box", _BLUE, (0.048, 0, 0.059), size_m=(0.15, 0.11, 0.064)),
        _solid("cylinder", _TEAL, (-0.104, 0, 0.052), radius_m=0.046, height_m=0.052),
    ]
    note = "Computed duty cycle · schematic chassis · " + report["stop_reason"].replace("_", " ")
    return solids, 0.31, note, charts


@cache
def _nano_photo(key):
    return everything_photo.nano(key, _data("nano-results")["cases"][key])


def model_view(key: str, value: float | None = None) -> dict:
    title, domain, band = _MODELS[key]
    photo = None
    if domain == "Classical":
        control_key = "mass_kg" if key == "rotor" else "initial_soc"
        parameter = _data(key)[control_key] if value is None else value
        solids, extent, note, charts = _classical(key, parameter)
        photo = {"object": "rover"}
        if key == "rotor":
            photo = {"object": "drone", "count": _data(key)["rotor_count"], "diameter_m": extent}
    elif domain == "Bio":
        solids, extent, note, charts = _cell(3 if value is None else value)
        cell = _data("bio-cell")[int(3 if value is None else value)]
        photo = everything_photo.microbe(cell["diameter_um"], cell["length_um"])
    else:
        solids, extent, note, charts = _nano(key)
        photo = _nano_photo(key)
    if key in everything_photo.DRAWN:
        note += " · picture: " + everything_photo.DRAWN[key]
    instances = []
    if solids:
        part = CatalogPart(
            id=key,
            name=title,
            category="custom",
            standard="Simulation display",
            material="Display geometry",
            solids=solids,
        )
        instances.append(Instance(instance_id=key, part=part, world_transform=Transform()))
    assembly = Assembly(id=key, name=title, instances=instances, free_standing=True)
    scene = EditSession(assembly).scene()
    return {
        "scene": scene,
        "extent_m": extent,
        "note": note,
        "charts": charts,
        "band": band,
        "photo": photo,
    }
