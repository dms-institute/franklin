"""Level 4 rung: measure what a medium computes, from its trajectory.

Sits at the same depth as the reduced model and consumes the same input. The
difference is what it returns: the reduced model returns a thing you can
simulate, this returns numbers you can optimise against.

It needs more than one trajectory. Fading memory is a statement about two
initial conditions and separability is a statement about two inputs, so this
backend runs the medium three times — nominal, perturbed start, contrasting
drive — rather than estimating those properties from one record. That triples
the cost and it is the honest price: the alternative is reporting a fading
memory number that was never measured.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ..core.provenance import simulated
from ..core.question import Question
from ..core.system import NanoSystem
from ..simulation.ladder import Level
from .metrics import ComputationalProfile, profile

COMPUTATIONAL_OBSERVABLES = frozenset(
    {
        "computational_profile",
        "memory_capacity",
        "nonlinearity_index",
        "effective_dimensionality",
        "fading_memory",
        "separability",
        "energy_per_sample_j",
    }
)


class ComputationalMatterBackend:
    """Characterise a medium as a reservoir."""

    level = Level.REDUCED
    name = "computational-matter:reservoir-battery"

    def produces(self) -> frozenset[str]:
        return COMPUTATIONAL_OBSERVABLES

    def requires(self) -> frozenset[str]:
        # All three, declared. Fading memory and separability are properties of
        # a *pair* of runs, so asking for one trajectory and reporting them
        # anyway would be reporting numbers that were never measured.
        return frozenset(
            {"state_trajectory", "perturbed_trajectory", "contrast_trajectory"}
        )

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        # The battery itself is linear algebra over a few hundred samples. The
        # two extra trajectories it needs are charged to the level that
        # produces them, not here.
        return 0.05

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Held-out scoring over a finite record. Memory capacity in particular
        # is a sum of thirty r-squared estimates, and its error accumulates.
        return 0.08

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        trajectory = inputs.get("state_trajectory")
        if trajectory is None:
            raise RuntimeError(f"{self.name} requires 'state_trajectory'")

        perturbed = inputs.get("perturbed_channels")
        if perturbed is None and inputs.get("perturbed_trajectory") is not None:
            perturbed = inputs["perturbed_trajectory"].channels
        contrast = inputs.get("contrast_channels")
        if contrast is None and inputs.get("contrast_trajectory") is not None:
            contrast = inputs["contrast_trajectory"].channels

        result = profile(
            trajectory.drive_v,
            trajectory.channels,
            trajectory.times_s,
            conductance=trajectory.conductance_s,
            perturbed_states=perturbed,
            contrast_states=contrast,
        )
        sigma = self.expected_sigma(system, question)
        return {
            "computational_profile": result,
            "memory_capacity": simulated(
                result.memory_capacity,
                "bits_equivalent",
                source=self.name,
                sigma=result.memory_capacity * sigma,
            ),
            "nonlinearity_index": simulated(
                result.nonlinearity,
                "fraction",
                source=self.name,
                sigma=result.nonlinearity * sigma,
            ),
            "effective_dimensionality": simulated(
                result.effective_dimensionality,
                "modes",
                source=self.name,
                sigma=result.effective_dimensionality * sigma,
            ),
            "fading_memory": simulated(
                result.fading_memory, "fraction", source=self.name,
                sigma=abs(result.fading_memory) * sigma,
            ),
            "separability": simulated(
                result.separability, "ratio", source=self.name,
                sigma=result.separability * sigma,
            ),
            "energy_per_sample_j": simulated(
                result.energy_per_sample_j, "J", source=self.name,
                sigma=result.energy_per_sample_j * sigma,
            ),
        }


def characterise(
    system: NanoSystem,
    *,
    steps: int = 400,
    seed: int = 0,
    amplitude: float = 0.05,
) -> tuple[ComputationalProfile, dict[str, Any]]:
    """Run the three trajectories and return the full profile.

    A convenience over the backend for callers that are not going through the
    planner — the optimiser and the MVP example both want the whole battery
    rather than one observable.
    """

    from ..simulation.particle.brownian import simulate

    rng = np.random.default_rng(seed)
    drive = rng.uniform(-amplitude, amplitude, size=steps)
    # Contrast drive: same statistics, different realisation. Separability
    # measured against a drive with different statistics would be measuring the
    # drive, not the medium.
    contrast_drive = rng.uniform(-amplitude, amplitude, size=steps)

    nominal = simulate(system, drive_waveform=drive, seed=seed)
    perturbed = simulate(
        system, drive_waveform=drive, seed=seed, init_seed=seed + 1000
    )
    contrast = simulate(system, drive_waveform=contrast_drive, seed=seed)

    result = profile(
        drive,
        nominal.channels,
        nominal.times_s,
        conductance=nominal.conductance_s,
        perturbed_states=perturbed.channels,
        contrast_states=contrast.channels,
    )
    return result, {
        "state_trajectory": nominal,
        "perturbed_channels": perturbed.channels,
        "contrast_channels": contrast.channels,
        "drive_waveform": drive,
    }
