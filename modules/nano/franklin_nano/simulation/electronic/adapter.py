"""Level 0 — electronic structure, through an external engine.

This module contains no quantum chemistry and will never contain any. It is an
adapter: it declares which observables genuinely require electronic structure,
locates a backing engine, and reports unavailable when there is none.

The temptation this file exists to refuse is the fallback. A Level 0 adapter
that quietly answers ``band_gap`` from a fitted correlation when no DFT code is
installed produces a number with the authority of a first-principles
calculation and the content of a guess, and every result downstream inherits
that. Unavailable is the honest answer, and the planner is built to carry it:
an unsatisfiable plan names the missing engine.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any

from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level

#: Engines this adapter knows how to drive. Each entry pairs the executable
#: name with a string that must appear in its ``--version`` output.
#:
#: The confirmation string is not defensive padding. Probing bare names found
#: ``orca`` on a stock Ubuntu box and reported Level 0 as wired — that ``orca``
#: is the GNOME screen reader. A name is not an identity, and an adapter that
#: accepts one will eventually hand a quantum-chemistry deck to an
#: accessibility tool and report whatever comes back as a band structure.
KNOWN_ENGINES: tuple[tuple[str, str], ...] = (
    ("pw.x", "Quantum ESPRESSO"),
    ("cp2k", "CP2K"),
    ("orca", "ORCA"),
    ("gpaw", "GPAW"),
    ("psi4", "Psi4"),
)
ENGINE_ENV_VAR = "FRANKLIN_NANO_DFT"

#: Observables that cannot be obtained any other way. Nothing above Level 1 can
#: see an electron, so a question naming one of these forces the deep rung.
ELECTRONIC_OBSERVABLES = frozenset(
    {
        "band_gap",
        "density_of_states",
        "charge_distribution",
        "orbital_energies",
        "junction_transmission",
        "binding_energy",
    }
)


def _identifies_as(path: str, confirmation: str) -> bool:
    """Whether the binary at ``path`` says it is the engine we think it is."""

    for flag in ("--version", "-v"):
        try:
            proc = subprocess.run(  # noqa: S603 - fixed flag, discovered path
                [path, flag],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        blob = f"{proc.stdout}\n{proc.stderr}"
        if confirmation.lower() in blob.lower():
            return True
    return False


class ElectronicStructureAdapter:
    """Adapter for a DFT / quantum-chemistry engine."""

    level = Level.ELECTRONIC
    name = "electronic:dft-adapter"

    def __init__(self, engine_path: str | None = None) -> None:
        self._engine = engine_path or self._discover()

    @staticmethod
    def _discover() -> str | None:
        override = os.environ.get(ENGINE_ENV_VAR)
        if override:
            return override if os.path.exists(override) else None
        for candidate, confirmation in KNOWN_ENGINES:
            found = shutil.which(candidate)
            if found and _identifies_as(found, confirmation):
                return found
        return None

    def produces(self) -> frozenset[str]:
        return ELECTRONIC_OBSERVABLES

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        if not self._engine:
            names = ", ".join(name for name, _ in KNOWN_ENGINES)
            return False, (
                f"no quantum-chemistry engine found; looked for {names} on PATH "
                f"(confirming each by version string) and ${ENGINE_ENV_VAR}"
            )
        # An engine on disk is necessary and not sufficient: this adapter still
        # has no input-deck writer or output parser. Reporting "wired" on the
        # strength of the binary alone would let the planner schedule a step
        # that cannot run, and a plan that fails at execution is worse than one
        # that was never offered.
        return False, (
            f"engine found at {self._engine} but this adapter has no input-deck "
            "writer or output parser yet"
        )

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        # Roughly cubic in electron count, and the electron count follows the
        # number of distinct molecular species rather than the cell size —
        # a periodic DFT cell is small however big the beaker is.
        molecules = max(1, sum(1 for s in system.species if s.kind == "molecule"))
        return 3600.0 * molecules**3

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Chemical accuracy on energetics, worse on transport. Stated rather
        # than assumed zero: DFT is not exact, it is systematically wrong in
        # ways that depend on the functional.
        return 0.02 if question.observable in {"binding_energy", "band_gap"} else 0.15

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        available, why = self.availability()
        if not available:
            raise RuntimeError(f"{self.name} cannot run: {why}")
        raise NotImplementedError(
            f"{self.name} located an engine at {self._engine!r} but the input-deck "
            "writer and output parser for it are not implemented. Wire them here; "
            "do not answer electronic-structure questions from another level."
        )
