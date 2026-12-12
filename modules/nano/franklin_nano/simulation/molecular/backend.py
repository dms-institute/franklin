"""Molecular rungs on the ladder, plus the external-tool adapters.

Two implemented rungs and three adapters, so a question about a DNA system is
planned and costed the same way a question about a colloid is.

The economics here are the opposite of the colloid case and worth noticing.
There, descending the ladder meant DFT: hours of cluster time, no engine
installed, and a planner that had to work hard to avoid going deep. Here the
deep rung is a nearest-neighbour sum that finishes in microseconds, so the
planner will happily answer binding questions at Level 1 and there is no reason
to approximate. The cost-penalised selection still applies — it just resolves
the other way, which is the sign that the mechanism is doing its job rather
than encoding a preference.
"""

from __future__ import annotations

import os
import shutil
from typing import Any

from ...core.provenance import literature, simulated
from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level
from . import crn, hybridization

HYBRIDIZATION_OBSERVABLES = frozenset(
    {
        "duplex_free_energy",
        "melting_temperature_c",
        "address_orthogonality",
    }
)

CRN_OBSERVABLES = frozenset(
    {
        "species_trajectory",
        "circuit_completion_fraction",
        "circuit_leak_fraction",
    }
)


def _sequences(system: NanoSystem) -> list[str]:
    """Sequence handles declared on the system, if any."""

    handles = system.interaction_models.get("handles", "")
    if handles:
        return [item.strip() for item in handles.split(",") if item.strip()]
    return []


class HybridizationBackend:
    """Level 1: duplex thermodynamics and address orthogonality."""

    level = Level.ATOMISTIC
    name = "molecular:nearest-neighbour-duplex"

    def produces(self) -> frozenset[str]:
        return HYBRIDIZATION_OBSERVABLES

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        sequences = _sequences(system)
        # Orthogonality is pairwise; everything else is linear.
        if question.observable == "address_orthogonality":
            return max(1e-4, 2.0e-6 * max(len(sequences), 1) ** 2)
        return 1.0e-5

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # The nearest-neighbour model reproduces measured melting temperatures
        # to a couple of degrees over its calibration range. Stated, not
        # assumed exact -- it is a fit to a finite set of duplexes.
        return 0.04

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        sequences = inputs.get("sequences") or _sequences(system)
        if not sequences:
            raise RuntimeError(
                f"{self.name} needs sequences; declare them in "
                "system.interaction_models['handles'] or pass 'sequences'"
            )
        magnesium = 0.0125
        sodium = 0.05
        if "magnesium_m" in system.conditions:
            magnesium = float(system.conditions["magnesium_m"].value)
        if "sodium_m" in system.conditions:
            sodium = float(system.conditions["sodium_m"].value)

        first = hybridization.duplex(
            sequences[0], sodium_m=sodium, magnesium_m=magnesium
        )
        report = hybridization.orthogonality(
            sequences, sodium_m=sodium, magnesium_m=magnesium
        )
        sigma = self.expected_sigma(system, question)
        return {
            "duplex_free_energy": literature(
                first.delta_g37_kcal_mol,
                "kcal/mol",
                source="unified nearest-neighbour parameters",
                sigma=abs(first.delta_g37_kcal_mol) * sigma,
            ),
            "melting_temperature_c": literature(
                first.melting_temperature_c,
                "degC",
                source="unified nearest-neighbour parameters",
                sigma=2.0,
            ),
            "address_orthogonality": simulated(
                report.margin_kcal_mol,
                "kcal/mol",
                source=self.name,
                sigma=abs(report.margin_kcal_mol) * sigma,
            ),
            "orthogonality_report": report,
        }


class ReactionNetworkBackend:
    """Level 2: stochastic kinetics of a strand-displacement circuit.

    Sits at the same rung as Brownian colloid dynamics and shares nothing with
    it. Well-mixed, no space, counts rather than positions.
    """

    level = Level.PARTICLE
    name = "molecular:gillespie-crn"

    def __init__(self, *, duration_s: float = 3600.0, samples: int = 200) -> None:
        self._duration = duration_s
        self._samples = samples

    def produces(self) -> frozenset[str]:
        return CRN_OBSERVABLES

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        # Gillespie cost is set by the number of reaction events, which scales
        # with molecule count rather than with simulated time.
        copies = 500.0
        return max(0.01, 4.0e-6 * copies * len(system.species or [1]) * 3)

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Exact for the master equation; error is sampling noise at the copy
        # numbers involved, so it falls as 1/sqrt(N).
        return 0.05

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        network = inputs.get("network")
        if network is None:
            network = crn.strand_displacement_circuit(
                toehold_nt=int(inputs.get("toehold_nt", 6))
            )
        result = crn.simulate(
            network, duration_s=self._duration, samples=self._samples
        )
        fluorescence = result.series("fluorescence")
        reporter_initial = network.species.get("reporter", 1)
        input_initial = network.species.get("input", 1)
        completion = float(fluorescence[-1]) / max(input_initial, 1)
        # Leak: signal produced beyond what the input could account for.
        leak = max(0.0, float(fluorescence[-1]) - input_initial) / max(
            reporter_initial, 1
        )
        sigma = self.expected_sigma(system, question)
        return {
            "species_trajectory": result,
            "circuit_completion_fraction": simulated(
                completion, "fraction", source=self.name, sigma=completion * sigma
            ),
            "circuit_leak_fraction": simulated(
                leak, "fraction", source=self.name, sigma=max(leak, 1e-6) * sigma
            ),
        }


# -- external tool adapters ------------------------------------------------ #


class _ToolAdapter:
    """Shared shape for the declared-but-unwired molecular tools."""

    level = Level.ATOMISTIC
    name = "molecular:tool"
    executables: tuple[str, ...] = ()
    env_var = ""
    observables: frozenset[str] = frozenset()
    purpose = ""

    def __init__(self) -> None:
        self._path = self._discover()

    def _discover(self) -> str | None:
        override = os.environ.get(self.env_var, "")
        if override and os.path.exists(override):
            return override
        for candidate in self.executables:
            found = shutil.which(candidate)
            if found:
                return found
        return None

    def produces(self) -> frozenset[str]:
        return self.observables

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        if not self._path:
            return False, (
                f"{self.purpose} unavailable; looked for "
                f"{', '.join(self.executables)} on PATH and ${self.env_var}"
            )
        return False, (
            f"found {self._path} but the input writer and output parser are not "
            "implemented"
        )

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        return 1.0

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        return 0.03

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        raise NotImplementedError(self.availability()[1])


class NupackAdapter(_ToolAdapter):
    """Full secondary-structure ensemble, which the pairwise proxy is not."""

    name = "molecular:nupack"
    executables = ("nupack", "pfunc")
    env_var = "FRANKLIN_NANO_NUPACK"
    observables = frozenset({"ensemble_free_energy", "pair_probabilities"})
    purpose = "NUPACK ensemble analysis"


class ViennaRnaAdapter(_ToolAdapter):
    """Secondary structure and cofolding."""

    name = "molecular:viennarna"
    executables = ("RNAfold", "RNAcofold", "RNAduplex")
    env_var = "FRANKLIN_NANO_VIENNARNA"
    observables = frozenset({"mfe_structure", "cofold_free_energy"})
    purpose = "ViennaRNA folding"


class OxdnaAdapter(_ToolAdapter):
    """Coarse-grained mechanics: origami folding, flexibility, forces."""

    level = Level.ATOMISTIC
    name = "molecular:oxdna"
    executables = ("oxDNA", "oxdna")
    env_var = "FRANKLIN_NANO_OXDNA"
    observables = frozenset(
        {"origami_flexibility_nm", "site_placement_sigma_nm", "folding_yield"}
    )
    purpose = "oxDNA coarse-grained mechanics"

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        # Minutes on a GPU rather than the microseconds of the analytic rungs.
        return 600.0

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        return 0.15
