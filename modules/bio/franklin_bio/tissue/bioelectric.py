"""Tissue-scale bioelectric pattern memory (Levin-shaped cartoon).

A remembered conductivity / setpoint pattern can restore a voltage field after
a scramble. That is the tissue-level question a pattern-maintenance garment
would need an answer to. This sheet does not couple to the whole-cell FBA
stack, does not invent perfusion or ECM, and does not drive tissue from an EM
suit — that adapter stays missing.

``multi_scale_validation`` stays false: a voltage sheet plus an *E. coli* pack
is not a coupled organism.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

import numpy as np

from ..core.provenance import Evidence, EvidenceAudit, Parameter
from .sheet import TissueError, correlation, div_grad, gradient_energy, pattern_field

_MAX_GRID = 48
_MAX_STEPS = 20_000
_MISSING = (
    "perfusion",
    "multicell_coupling",
    "extracellular_matrix_mechanics",
    "tissue_em_coupling",
    "individual_anatomy",
    "physical_validation",
)


def _parameter(name: str, value: float, unit: str) -> Parameter:
    return Parameter(
        name,
        value,
        unit,
        Evidence.ASSUMED,
        source="researcher-declared tissue cartoon",
    )


@dataclass(slots=True)
class BioelectricTrace:
    times_s: np.ndarray
    voltage: np.ndarray
    conductance: np.ndarray
    setpoint: np.ndarray
    correlation_before: float
    correlation_after: float
    sharpness_ratio: float
    stable: bool
    dt: float
    dx: float
    notes: list[str]
    audit: EvidenceAudit
    spec_sha256: str

    def restored(self) -> bool:
        return (
            self.stable
            and self.correlation_after > self.correlation_before + 0.05
            and self.correlation_after > 0.3
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": "tissue_bioelectric",
            "stable": self.stable,
            "restored": self.restored(),
            "correlation_before": round(self.correlation_before, 5),
            "correlation_after": round(self.correlation_after, 5),
            "sharpness_ratio": round(self.sharpness_ratio, 5),
            "dt": self.dt,
            "dx": self.dx,
            "grid": int(self.voltage.shape[0]),
            "duration_s": float(self.times_s[-1]) if len(self.times_s) else 0.0,
            "last_voltage": np.round(self.voltage, 5).tolist(),
            "conductance": np.round(self.conductance, 5).tolist(),
            "setpoint": np.round(self.setpoint, 5).tolist(),
            "audit": self.audit.as_dict(),
            "notes": list(self.notes),
            "spec_sha256": self.spec_sha256,
            "geometry": "periodic_square_sheet",
            "fidelity": "estimated",
            "physical_validation": False,
            "multi_scale_validation": False,
            "missing": list(_MISSING),
            "equations": [
                "tau_v * dV/dt = kappa * divgrad(D, V) - (V - Vstar) + I",
                "D, Vstar frozen (pattern memory lives in D and the setpoint)",
            ],
        }


def example_tissue_specs() -> dict[str, dict[str, Any]]:
    return {
        "restore": {
            "name": "restore",
            "grid": 16,
            "extent_m": 0.002,
            "dt_s": 0.001,
            "duration_s": 0.12,
            "tau_v": 0.02,
            "kappa": 1.0e-6,
            "D_kind": "ring",
            "Vstar_kind": "gradient",
            "V_kind": "noise",
            "V_sigma": 1.2,
            "seed": 0,
            "notes": [
                "Scrambled V, frozen ring D and left-right Vstar. Correlation "
                "with the setpoint should rise. Not a morphogenetic field of "
                "a real embryo, and not an EM suit."
            ],
        },
        "isotropic_smear": {
            "name": "isotropic_smear",
            "grid": 16,
            "extent_m": 0.002,
            "dt_s": 0.001,
            "duration_s": 0.12,
            "tau_v": 0.02,
            "kappa": 1.5e-6,
            "D_kind": "uniform",
            "D_high": 1.0,
            "Vstar_kind": "ring",
            "Vstar_high": 1.0,
            "Vstar_low": -0.2,
            "V_kind": "noise",
            "V_sigma": 1.2,
            "seed": 1,
            "notes": [
                "Known failure: high isotropic D averages neighbours and "
                "blurs the restored pattern. A bulk EM bath would do this; "
                "patterned conductance would not."
            ],
        },
    }


def simulate_bioelectric(spec: dict[str, Any] | None = None) -> BioelectricTrace:
    """Integrate the tissue voltage sheet. D and Vstar stay frozen."""

    spec = dict(spec or example_tissue_specs()["restore"])
    grid = int(spec.get("grid") or 16)
    if grid < 8 or grid > _MAX_GRID:
        raise TissueError(f"grid must be between 8 and {_MAX_GRID}")
    extent = float(spec.get("extent_m") or 0.002)
    if extent <= 0.0:
        raise TissueError("extent_m must be positive")
    dx = extent / grid
    dt = float(spec.get("dt_s") or 0.001)
    duration = float(spec.get("duration_s") or 0.1)
    if dt <= 0.0 or duration <= 0.0:
        raise TissueError("dt_s and duration_s must be positive")
    steps = int(round(duration / dt))
    if steps > _MAX_STEPS:
        raise TissueError(f"{steps} steps exceeds the {_MAX_STEPS} cap")
    tau_v = float(spec.get("tau_v") or 0.02)
    kappa = float(spec.get("kappa") or 1.0e-6)
    if tau_v <= 0.0:
        raise TissueError("tau_v must be positive")
    seed = int(spec.get("seed") or 0)
    dens = pattern_field(
        str(spec.get("D_kind") or "ring"),
        grid,
        high=float(spec.get("D_high", 1.0)),
        low=float(spec.get("D_low", 0.05)),
        width_cells=float(spec.get("width_cells", 2.0)),
        radius_cells=float(spec.get("radius_cells", grid * 0.28)),
    )
    setpoint = pattern_field(
        str(spec.get("Vstar_kind") or "gradient"),
        grid,
        amplitude=float(spec.get("Vstar_amplitude", 1.0)),
        high=float(spec.get("Vstar_high", 1.0)),
        low=float(spec.get("Vstar_low", -0.2)),
        width_cells=float(spec.get("width_cells", 2.0)),
        radius_cells=float(spec.get("radius_cells", grid * 0.28)),
    )
    voltage = pattern_field(
        str(spec.get("V_kind") or "noise"),
        grid,
        sigma=float(spec.get("V_sigma", 1.0)),
        seed=seed,
    )
    corr0 = correlation(voltage, setpoint)
    notes = list(spec.get("notes") or [])
    rec = 0.2 * dx * dx / max(abs(kappa), 1e-18)
    if dt > rec:
        notes.append(
            f"dt={dt:.4g} s exceeds the {rec:.4g} s stability hint; "
            "a checkerboard is numerics, not bioelectric pattern"
        )
    stable = True
    times: list[float] = []
    for step in range(steps):
        flux = div_grad(dens, voltage, dx)
        voltage = voltage + dt * (kappa * flux - (voltage - setpoint) / tau_v)
        if not np.isfinite(voltage).all():
            stable = False
            notes.append("integration diverged; no restoration claim from this run")
            break
        if step % max(1, steps // 40) == 0:
            times.append(step * dt)
    corr1 = correlation(voltage, setpoint) if stable else corr0
    star_e = gradient_energy(setpoint, dx)
    sharp = (
        0.0
        if star_e <= 1e-18
        else gradient_energy(voltage, dx) / star_e
    )
    digest = hashlib.sha256(
        json.dumps(spec, sort_keys=True, default=str).encode()
    ).hexdigest()
    return BioelectricTrace(
        times_s=np.asarray(times, dtype=float),
        voltage=voltage,
        conductance=dens,
        setpoint=setpoint,
        correlation_before=corr0,
        correlation_after=corr1,
        sharpness_ratio=sharp,
        stable=stable,
        dt=dt,
        dx=dx,
        notes=notes,
        audit=EvidenceAudit(
            result="tissue_bioelectric",
            parameters=[
                _parameter("tau_v", tau_v, "s"),
                _parameter("kappa", kappa, "m2/s"),
                _parameter("extent_m", extent, "m"),
            ],
        ),
        spec_sha256=digest,
    )
