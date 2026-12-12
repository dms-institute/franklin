"""Level 1 — molecular dynamics, through an external engine.

Same discipline as Level 0: an adapter, not a solver. Franklin should not grow
its own MD engine when LAMMPS, GROMACS and OpenMM exist and are validated in a
way a new one would not be for years.

Level 1's real job in this module is supplying *parameters upward*. The
particle level needs a pair-interaction strength and a diffusion coefficient;
those can be specified, taken from literature, or computed here from atomic
detail. That is the upward propagation of section 5, and it is why this rung
declares observables that read like coefficients rather than answers.
"""

from __future__ import annotations

import os
import shutil
from typing import Any

from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level

#: Executable paired with a string its ``--version`` output must contain. See
#: the electronic adapter for why a bare name is not enough.
KNOWN_ENGINES: tuple[tuple[str, str], ...] = (
    ("lmp", "LAMMPS"),
    ("lmp_serial", "LAMMPS"),
    ("gmx", "GROMACS"),
    ("openmm", "OpenMM"),
    ("namd2", "NAMD"),
)
ENGINE_ENV_VAR = "FRANKLIN_NANO_MD"

#: What atomistic detail supplies to the levels above it.
ATOMISTIC_OBSERVABLES = frozenset(
    {
        "pair_interaction_energy_kt",
        "self_diffusion_m2_s",
        "interfacial_tension_n_m",
        "solvation_structure",
        "thermal_conductivity_w_mk",
    }
)


class MolecularDynamicsAdapter:
    """Adapter for an MD engine."""

    level = Level.ATOMISTIC
    name = "atomistic:md-adapter"

    def __init__(self, engine_path: str | None = None) -> None:
        self._engine = engine_path or self._discover()

    @staticmethod
    def _discover() -> str | None:
        from ..electronic.adapter import _identifies_as

        override = os.environ.get(ENGINE_ENV_VAR)
        if override:
            return override if os.path.exists(override) else None
        for candidate, confirmation in KNOWN_ENGINES:
            found = shutil.which(candidate)
            if found and _identifies_as(found, confirmation):
                return found
        return None

    def produces(self) -> frozenset[str]:
        return ATOMISTIC_OBSERVABLES

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        if not self._engine:
            names = ", ".join(name for name, _ in KNOWN_ENGINES)
            return False, (
                f"no molecular-dynamics engine found; looked for {names} on PATH "
                f"(confirming each by version string) and ${ENGINE_ENV_VAR}"
            )
        return False, (
            f"engine found at {self._engine} but this adapter has no topology "
            "writer or trajectory reader yet"
        )

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        # Linear in atom count, and atom count scales with the cell volume.
        volume_nm3 = 1e27 * (
            system.geometry.extent_m[0]
            * system.geometry.extent_m[1]
            * system.geometry.extent_m[2]
        )
        return max(60.0, 0.5 * volume_nm3)

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Force-field error dominates and does not shrink with sampling.
        return 0.10

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        available, why = self.availability()
        if not available:
            raise RuntimeError(f"{self.name} cannot run: {why}")
        raise NotImplementedError(
            f"{self.name} located an engine at {self._engine!r} but the topology "
            "writer and trajectory reader for it are not implemented."
        )
