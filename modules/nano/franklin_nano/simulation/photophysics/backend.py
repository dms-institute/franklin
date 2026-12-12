"""Level 3 rung: optical coupling and read-out for an emitter/sensor design."""

from __future__ import annotations

from typing import Any

from ...core.provenance import simulated
from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level
from .transfer import fret_efficiency, placement_tolerance

PHOTOPHYSICS_OBSERVABLES = frozenset(
    {
        "fret_efficiency",
        "coupling_placement_spread",
        "readout_contrast",
    }
)


class PhotophysicsBackend:
    """Energy transfer and how much of it survives the scaffold's tolerances.

    Level 3 rather than 2: it is a continuum-scale description of the field
    between two points, and it consumes geometry rather than producing it. A
    closed form, so it is nearly free — which is what lets the planner answer
    optical questions without ever touching a particle simulation.
    """

    level = Level.CONTINUUM
    name = "photophysics:forster-transfer"

    def produces(self) -> frozenset[str]:
        return PHOTOPHYSICS_OBSERVABLES

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        return 0.02

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Dominated by the orientation factor, which is assumed isotropic and
        # is not isotropic on a rigid scaffold. That is the honest floor.
        return 0.15

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        separation = float(inputs.get("separation_nm", 5.0))
        forster = float(inputs.get("forster_nm", 5.0))
        sigma_nm = float(inputs.get("placement_sigma_nm", 2.0))
        mode = str(inputs.get("readout_mode", "single_particle"))
        ensemble = int(inputs.get("ensemble_size", 1))

        efficiency = float(fret_efficiency(separation, forster))
        tolerance = placement_tolerance(
            placement_sigma_nm=sigma_nm,
            nominal_separation_nm=separation,
            forster_nm=forster,
            readout_mode=mode,
            ensemble_size=ensemble,
        )
        sigma = self.expected_sigma(system, question)
        # Contrast between the bound and unbound states of a sensor: what a
        # readout actually has to discriminate.
        unbound = float(fret_efficiency(separation * 1.5, forster))
        contrast = abs(efficiency - unbound) / max(efficiency, 1e-9)
        return {
            "fret_efficiency": simulated(
                efficiency, "fraction", source=self.name, sigma=efficiency * sigma
            ),
            "coupling_placement_spread": simulated(
                tolerance.effective_decades(),
                "decades",
                source=self.name,
                sigma=tolerance.effective_decades() * sigma,
            ),
            "readout_contrast": simulated(
                contrast, "fraction", source=self.name, sigma=contrast * sigma
            ),
            "placement_tolerance": tolerance,
        }
