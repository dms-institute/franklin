"""Explicit rotor swept-disk clearance and the hover wrapper that uses it.

``rotor_clearance`` finds rotors inside an assembly and checks coplanar disk
pairs. This module takes the geometry as declared numbers instead, so an agent
can test a layout before any CAD exists, and it also checks each disk against
declared obstacle boxes (hub, trays, battery, housing).

Each rotor is a solid cylinder: radius ``diameter_m / 2`` and a small axial
thickness, centred on ``center_m`` with unit ``axis``. Clearance is the signed
minimum distance between solids in metres; negative means interpenetration.

Methods, reported per pair:

* ``exact_parallel`` — two disks with parallel axes. Distance between two
  coaxially oriented cylinders factors into a lateral and an axial term.
* ``exact_axis_aligned`` — a disk whose axis is a coordinate axis against an
  axis-aligned box. Both are products of a planar set and an interval, so the
  distance is exact.
* ``sampled`` — any other orientation. Deterministic samples estimate
  clearance. A sampled pair can miss interference between samples.

Pure Python and numpy; no randomness.
"""

from __future__ import annotations

import math
from typing import Annotated, Any

import numpy as np
from pydantic import Field, ValidationError, field_validator

from ..core.primitives import content_hash
from ..harness_gate import gated
from .classical import ClassicalInput, Label, Nonnegative, Positive

Vec3 = tuple[float, float, float]

SCHEMA = "franklin.rotor_interference.v1"
_PARALLEL_TOL = 1e-9
_SAMPLE_RINGS = 12
_SAMPLE_SPOKES = 180


class RotorSpec(ClassicalInput):
    name: Label | None = None
    center_m: Vec3
    axis: Vec3 = Field(description="Disk normal; normalised internally. Required.")
    diameter_m: Positive
    thickness_m: Nonnegative | None = None

    @field_validator("axis")
    @classmethod
    def _nonzero_axis(cls, value: Vec3) -> Vec3:
        if math.hypot(*value) <= 0:
            raise ValueError("axis must be a nonzero vector")
        return value


class ObstacleBox(ClassicalInput):
    name: Label
    min_m: Vec3
    max_m: Vec3

    @field_validator("max_m")
    @classmethod
    def _ordered(cls, value: Vec3, info: Any) -> Vec3:
        low = info.data.get("min_m")
        if low is not None and any(h < lo for lo, h in zip(low, value, strict=True)):
            raise ValueError("max_m must be >= min_m on every axis")
        return value


class ClearanceInput(ClassicalInput):
    source: Label | None = None
    rotors: Annotated[tuple[RotorSpec, ...], Field(min_length=1)]
    obstacles: tuple[ObstacleBox, ...] = ()
    min_tip_clearance_m: Nonnegative
    #: Applied to rotors that do not declare ``thickness_m``. Zero is an ideal
    #: planar disk; the value used is echoed in the report, never hidden.
    disk_thickness_m: Nonnegative = 0.0


def _unit(v: Any) -> np.ndarray:
    a = np.asarray(v, dtype=float)
    return a / np.linalg.norm(a)


def _basis(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    helper = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(n, helper)
    u /= np.linalg.norm(u)
    return u, np.cross(n, u)


class _Disk:
    def __init__(self, spec: RotorSpec, index: int, default_t: float) -> None:
        self.name = spec.name or f"rotor_{index + 1}"
        self.c = np.asarray(spec.center_m, dtype=float)
        self.n = _unit(spec.axis)
        self.r = spec.diameter_m / 2
        self.t = spec.thickness_m if spec.thickness_m is not None else default_t
        self.thickness_source = "declared" if spec.thickness_m is not None else "input_default"

    def point_distance(self, p: np.ndarray) -> np.ndarray:
        """Signed-ish distance from points (N,3) to the cylinder (<=0 inside)."""
        d = p - self.c
        a = d @ self.n
        radial = np.linalg.norm(d - np.outer(a, self.n), axis=1)
        da = np.abs(a) - self.t / 2
        dr = radial - self.r
        outside = np.hypot(np.maximum(da, 0), np.maximum(dr, 0))
        inside = np.minimum(np.maximum(da, dr), 0)
        return outside + inside

    def samples(self) -> tuple[np.ndarray, float]:
        u, v = _basis(self.n)
        angles = np.linspace(0, 2 * math.pi, _SAMPLE_SPOKES, endpoint=False)
        radii = np.linspace(0, self.r, _SAMPLE_RINGS + 1)
        faces = [-self.t / 2, self.t / 2] if self.t > 0 else [0.0]
        pts = [
            self.c + h * self.n + rad * (math.cos(th) * u + math.sin(th) * v)
            for h in faces
            for rad in radii
            for th in angles
        ]
        spacing = max(self.r / _SAMPLE_RINGS, 2 * math.pi * self.r / _SAMPLE_SPOKES)
        return np.asarray(pts), spacing


def _combine(lateral: float, axial: float) -> float:
    if lateral > 0 and axial > 0:
        return math.hypot(lateral, axial)
    if lateral > 0:
        return lateral
    if axial > 0:
        return axial
    return max(lateral, axial)


def _disk_disk(a: _Disk, b: _Disk) -> dict[str, Any]:
    d = b.c - a.c
    if abs(abs(float(a.n @ b.n)) - 1) < _PARALLEL_TOL:
        h = float(d @ a.n)
        rho = float(np.linalg.norm(d - h * a.n))
        lateral = rho - a.r - b.r
        axial = abs(h) - (a.t + b.t) / 2
        return {
            "clearance_m": lateral if a.t == b.t == 0 and axial == 0 else _combine(lateral, axial),
            "method": "exact_parallel",
            "lateral_gap_m": lateral,
            "axial_gap_m": axial,
            "plan_overlap": lateral < 0,
        }
    pa, sa = a.samples()
    pb, sb = b.samples()
    clearance = float(min(b.point_distance(pa).min(), a.point_distance(pb).min()))
    return {
        "clearance_m": clearance,
        "method": "sampled",
        "sample_spacing_m": max(sa, sb),
        "plan_overlap": None,
    }


def _rect_distance(p: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> float:
    """Signed distance from a point to an axis-aligned rectangle/box."""
    outside = np.maximum(np.maximum(lo - p, p - hi), 0)
    if np.any(outside > 0):
        return float(np.linalg.norm(outside))
    return -float(np.min(np.minimum(p - lo, hi - p)))


def _disk_box(disk: _Disk, box: ObstacleBox) -> dict[str, Any]:
    lo = np.asarray(box.min_m, dtype=float)
    hi = np.asarray(box.max_m, dtype=float)
    k = int(np.argmax(np.abs(disk.n)))
    if abs(abs(disk.n[k]) - 1) < _PARALLEL_TOL:
        plane = [i for i in range(3) if i != k]
        in_plane = _rect_distance(disk.c[plane], lo[plane], hi[plane])
        lateral = in_plane - disk.r
        top, bottom = disk.c[k] + disk.t / 2, disk.c[k] - disk.t / 2
        axial = max(lo[k] - top, bottom - hi[k])
        return {
            "clearance_m": _combine(lateral, axial),
            "method": "exact_axis_aligned",
            "lateral_gap_m": lateral,
            "axial_gap_m": axial,
        }
    pts, spacing = disk.samples()
    box_dist = min(_rect_distance(p, lo, hi) for p in pts)
    grid = np.stack(
        np.meshgrid(*(np.linspace(lo[i], hi[i], 9) for i in range(3)), indexing="ij"), -1
    ).reshape(-1, 3)
    clearance = float(min(box_dist, disk.point_distance(grid).min()))
    return {"clearance_m": clearance, "method": "sampled", "sample_spacing_m": spacing}


@gated("rotor_interference.check_rotor_disk_clearance")
def check_rotor_disk_clearance(data: ClearanceInput) -> dict[str, Any]:
    """Every rotor disk against every other disk and every declared obstacle."""
    disks = [_Disk(spec, i, data.disk_thickness_m) for i, spec in enumerate(data.rotors)]
    names = [d.name for d in disks]
    if len(set(names)) != len(names):
        raise ValueError("rotor names must be unique")
    pairs: list[dict[str, Any]] = []
    for i, a in enumerate(disks):
        for b in disks[i + 1 :]:
            pairs.append({"a": a.name, "b": b.name, "kind": "rotor_rotor", **_disk_disk(a, b)})
        for box in data.obstacles:
            pairs.append({"a": a.name, "b": box.name, "kind": "rotor_obstacle", **_disk_box(a, box)})
    for pair in pairs:
        pair["evidence"] = "estimated" if pair["method"] == "sampled" else "computed"
        pair["required_m"] = data.min_tip_clearance_m
        pair["interference"] = pair["clearance_m"] < 0
        pair["passed"] = pair["clearance_m"] >= data.min_tip_clearance_m
    failing = [p for p in pairs if not p["passed"]]
    overlaps = [p for p in pairs if p["kind"] == "rotor_rotor" and p.get("plan_overlap")]
    evidence = "estimated" if any(pair["evidence"] == "estimated" for pair in pairs) else "computed"
    report = {
        "schema": SCHEMA,
        "status": evidence,
        "evidence": evidence,
        "physical_validation": False,
        "source": data.source,
        "input_sha256": content_hash(data.model_dump(mode="json")),
        "passed": not failing,
        "rotor_count": len(disks),
        "obstacle_count": len(data.obstacles),
        "min_tip_clearance_m": data.min_tip_clearance_m,
        "disk_thickness_m": {
            d.name: {"value": d.t, "evidence": d.thickness_source} for d in disks
        },
        "pairs": pairs,
        "failing_pairs": [(p["a"], p["b"]) for p in failing],
        "worst_pair": min(pairs, key=lambda p: p["clearance_m"]) if pairs else None,
        "disk_plan_overlaps": [(p["a"], p["b"]) for p in overlaps],
        "evidence_labels": {
            "geometry": "declared",
            "clearance_m": evidence,
            "obstacle_bounds": "declared (axis-aligned boxes; conservative for non-box shapes)",
        },
        "not_included": [
            "blade flex, motor bells and hardware unless declared as obstacles",
            "obstacle shapes beyond their axis-aligned bounding boxes",
        ],
    }
    return {**report, "artifact_sha256": content_hash(report)}


def disk_overlap_warnings(rotors: list[dict[str, Any]] | None, thickness_m: float = 0.0) -> list[str]:
    """Warnings for rotor disks overlapping in plan (invalidates disk-area sums)."""
    if not rotors:
        return []
    specs = [RotorSpec.model_validate(r) for r in rotors]
    disks = [_Disk(s, i, thickness_m) for i, s in enumerate(specs)]
    warnings = []
    for i, a in enumerate(disks):
        for b in disks[i + 1 :]:
            res = _disk_disk(a, b)
            if res.get("plan_overlap"):
                warnings.append(
                    f"rotor disks {a.name} and {b.name} overlap in plan by "
                    f"{-res['lateral_gap_m']:.4f} m (axial gap {res['axial_gap_m']:.4f} m); "
                    "the isolated equal-disk-area momentum assumption is invalid for this pair"
                )
    return warnings


def fault(kind: str, message: str, **extra: Any) -> dict[str, Any]:
    return {
        "ok": False,
        "error_kind": kind,
        "error": message,
        "physical_validation": False,
        **extra,
    }


def validation_fault(exc: ValidationError) -> dict[str, Any]:
    errors = [
        {"loc": ".".join(str(x) for x in e["loc"]), "type": e["type"], "msg": e["msg"]}
        for e in exc.errors(include_url=False, include_input=False)
    ]
    missing = [e["loc"] for e in errors if e["type"] == "missing"]
    return fault(
        "validation",
        f"{len(errors)} invalid or missing field(s)",
        errors=errors,
        missing=missing,
    )


_ROTOR_REQUIRED = ("source", "mass_kg", "rotor_count", "diameter_m", "air_density_kg_m3")


@gated("rotor_interference.run_rotor_hover")
def run_rotor_hover(scenario: dict[str, Any], rotors: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Momentum-theory hover with evidence labels and typed faults.

    ``figure_of_merit`` may be absent or null: ideal (momentum) quantities are
    still computed and every shaft-power-dependent value is reported missing.
    """
    from .aerial import GRAVITY_M_S2
    from .classical_rotor import RotorScenario, solve_rotor_airflow

    if not isinstance(scenario, dict):
        return fault("validation", "scenario must be an object")
    absent = [k for k in _ROTOR_REQUIRED if scenario.get(k) is None]
    if absent:
        return fault("missing", "required rotor inputs are missing", missing=absent)
    try:
        warnings = disk_overlap_warnings(rotors)
    except ValidationError as exc:
        return validation_fault(exc)
    if rotors and len(rotors) != scenario.get("rotor_count"):
        warnings.append(
            f"rotor layout lists {len(rotors)} disks but rotor_count is {scenario.get('rotor_count')}"
        )
    fom = scenario.get("figure_of_merit")
    data = {k: v for k, v in scenario.items() if k in RotorScenario.model_fields}
    missing: list[str] = []
    if fom is None:
        data["figure_of_merit"] = 1.0
        data.pop("shaft_power_available_each_w", None)
        missing += ["figure_of_merit", "shaft_power_required_w", "thrust_available_n"]
    unknown = sorted(set(scenario) - set(RotorScenario.model_fields))
    if unknown:
        return fault("validation", "unknown scenario keys", unknown=unknown)
    try:
        parsed = RotorScenario.model_validate(data)
    except ValidationError as exc:
        return validation_fault(exc)
    result = solve_rotor_airflow(parsed)
    if fom is None:
        result["shaft_power_required_w"] = None
        result["thrust_available_n"] = None
        result["thrust_to_weight"] = None
        result["figure_of_merit"] = None
    elif scenario.get("shaft_power_available_each_w") is None:
        missing += ["shaft_power_available_each_w", "thrust_available_n"]
    labels = {
        "mass_kg": "declared",
        "rotor_count": "declared",
        "diameter_m": "declared",
        "air_density_kg_m3": "declared",
        "figure_of_merit": "declared" if fom is not None else "missing",
        "shaft_power_available_each_w": (
            "declared" if scenario.get("shaft_power_available_each_w") is not None else "missing"
        ),
        "thrust_required_n": "computed",
        "induced_velocity_m_s": "estimated",
        "ideal_power_w": "estimated",
        "shaft_power_required_w": "estimated" if fom is not None else "missing",
        "thrust_available_n": "estimated" if result["thrust_available_n"] is not None else "missing",
    }
    out = {
        "ok": True,
        **result,
        "evidence": "estimated",
        "method": "momentum_theory",
        "gravity_m_s2": GRAVITY_M_S2,
        "evidence_labels": labels,
        "missing": sorted(set(missing)),
        "warnings": warnings,
        "disk_area_assumption_valid": not any("overlap in plan" in w for w in warnings),
    }
    return out


# ----------------------------------------------------------------- sessions


def _matrix(transform: Any) -> np.ndarray | None:
    m = getattr(transform, "matrix", None)
    if m is None:
        return None
    return np.asarray(m() if callable(m) else m, dtype=float)


def session_rotor_layout(assembly: Any) -> dict[str, Any]:
    """Rotor disks and obstacle boxes derived from a live assembly.

    Rotors are instances whose part declares ``collision_proxy ==
    'propeller_swept_disk'`` or ``builder == 'propeller'``. Diameter comes from
    the declared performance record, else is reported missing. Obstacles are
    per-solid world AABBs of every other instance except a rotor's direct mate
    parent (its motor/hub), which by construction touches the disk.
    """
    placements = assembly.solve()
    rotors: list[dict[str, Any]] = []
    missing: list[str] = []
    exclude: set[str] = set()
    parents = {m.child: m.parent for m in getattr(assembly, "mates", []) if hasattr(m, "child")}
    for inst in assembly.instances:
        params = getattr(inst.part, "parameters", {}) or {}
        if params.get("collision_proxy") != "propeller_swept_disk" and params.get("builder") != "propeller":
            continue
        exclude.add(inst.instance_id)
        if inst.instance_id in parents:
            exclude.add(parents[inst.instance_id])
        diameter = (params.get("performance") or {}).get("diameter_m")
        if diameter is None:
            missing.append(f"{inst.instance_id}.diameter_m")
            continue
        m = _matrix(placements[inst.instance_id])
        centre = m[:3, 3] if m is not None else np.asarray(placements[inst.instance_id].position_m)
        axis = m[:3, 2] if m is not None else np.array([0.0, 0.0, 1.0])
        rotors.append(
            {
                "name": inst.instance_id,
                "center_m": [float(v) for v in centre],
                "axis": [float(v) for v in axis],
                "diameter_m": float(diameter),
                "thickness_m": float(params.get("collision_height_m") or 0.0),
            }
        )
    obstacles: list[dict[str, Any]] = []
    for inst in assembly.instances:
        if inst.instance_id in exclude:
            continue
        pose = placements[inst.instance_id]
        solids = list(getattr(inst.part, "solids", []) or [])
        meshes = []
        for solid in solids:
            try:
                meshes.append(solid.mesh().transformed(pose))
            except Exception:  # noqa: BLE001 - fall back to the part envelope
                meshes = []
                break
        if not meshes:
            meshes = [inst.part.collision_mesh().transformed(pose)]
        for j, mesh in enumerate(meshes):
            lo, hi = mesh.bounds()
            obstacles.append(
                {
                    "name": f"{inst.instance_id}#{j}" if len(meshes) > 1 else inst.instance_id,
                    "min_m": [float(v) for v in lo],
                    "max_m": [float(v) for v in hi],
                }
            )
    return {"rotors": rotors, "obstacles": obstacles, "missing": missing, "excluded": sorted(exclude)}


__all__ = [
    "ClearanceInput",
    "ObstacleBox",
    "RotorSpec",
    "check_rotor_disk_clearance",
    "disk_overlap_warnings",
    "run_rotor_hover",
    "session_rotor_layout",
]
