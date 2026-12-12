"""Gene expression: the second formalism, and the one that costs.

Transcription and translation as a stochastic process, advanced by tau-leaping.
Stochastic rather than ODE because mRNA lives at one to ten copies per cell,
and at those numbers the mean is not the behaviour — expression arrives in
bursts, and protein noise inherited from mRNA noise is a real constraint on
any design that depends on a threshold.

Its role in the template is not to be interesting on its own. It is to *cost
something*. Protein synthesis is the largest ATP consumer in a growing cell, so
expression is what converts the metabolic model's answer from a capacity
ceiling into a prediction: given that the cell must build this proteome, how
fast can it actually grow?

Per gene::

    DNA  --k_tx-->  mRNA          transcription
    mRNA --k_dm-->  .             degradation
    mRNA --k_tl-->  mRNA + protein  translation
    protein --mu--> .             dilution by growth

Dilution is the growth rate, which is what the metabolism submodel supplies.
That is the shared state, and it runs both ways.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..core.provenance import Evidence, EvidenceAudit, Parameter

#: ATP equivalents consumed per peptide bond formed. Four is the textbook
#: figure: two for charging the tRNA, two more for elongation.
ATP_PER_PEPTIDE_BOND = 4.0

#: Seconds per hour, since growth rates are quoted per hour and kinetics per
#: second, and mixing those up silently is a classic way to be wrong by 3600.
SECONDS_PER_HOUR = 3600.0


@dataclass(slots=True)
class GeneExpressionSpec:
    """Kinetics for one gene."""

    gene: str
    #: Transcription initiation rate, mRNA per second per gene copy.
    k_transcription_per_s: float = 0.02
    #: mRNA degradation rate, per second. E. coli mRNA half-life ~5 min.
    k_mrna_decay_per_s: float = 0.0023
    #: Translation initiation rate, protein per second per mRNA.
    k_translation_per_s: float = 0.05
    #: Protein length, for the ATP cost of building one.
    length_aa: int = 300
    #: Active degradation beyond dilution. Most bacterial proteins are stable.
    k_protein_decay_per_s: float = 0.0

    def steady_state_mrna(self) -> float:
        if self.k_mrna_decay_per_s <= 0.0:
            return math.inf
        return self.k_transcription_per_s / self.k_mrna_decay_per_s

    def steady_state_protein(self, growth_rate_per_h: float) -> float:
        """Protein copies at steady state under dilution by growth.

        Dilution usually dominates degradation in bacteria, which is why growth
        rate appears here at all — a faster-growing cell holds *fewer* copies
        of a constitutively expressed protein, not more.
        """

        dilution = growth_rate_per_h / SECONDS_PER_HOUR
        loss = dilution + self.k_protein_decay_per_s
        if loss <= 0.0:
            return math.inf
        return self.k_translation_per_s * self.steady_state_mrna() / loss


@dataclass(slots=True)
class ExpressionState:
    """Counts, and what they cost."""

    mrna: dict[str, float] = field(default_factory=dict)
    protein: dict[str, float] = field(default_factory=dict)
    #: ATP demand from translation, mmol/gDW/h, ready for the flux problem.
    atp_demand_mmol_gdw_h: float = 0.0
    total_protein: float = 0.0
    #: Factor by which the modelled gene subset was scaled to a whole proteome.
    #: 1.0 means no extrapolation was applied.
    proteome_scale: float = 1.0
    converged: bool = True

    def noise_cv(self, gene: str) -> float:
        """Coefficient of variation of a protein level, from its mRNA burst.

        Low-copy mRNA is the dominant noise source; a gene making one mRNA at a
        time produces protein in bursts whose spread is what a threshold-based
        design has to tolerate.
        """

        copies = self.protein.get(gene, 0.0)
        return 1.0 / math.sqrt(copies) if copies > 0 else math.inf

    def as_dict(self) -> dict[str, Any]:
        return {
            "n_genes": len(self.protein),
            "total_protein_copies": round(self.total_protein, 1),
            "atp_demand_mmol_gdw_h": round(self.atp_demand_mmol_gdw_h, 4),
            "proteome_scale": round(self.proteome_scale, 2),
            "extrapolated": self.proteome_scale > 1.0,
            "converged": self.converged,
        }


#: Cell mass used to convert molecule counts into the flux problem's units.
#: A gram of dry weight is roughly 5e11 average E. coli cells; the conversion
#: is what lets a per-cell count meet a per-gram flux, and getting it wrong is
#: the easiest way to produce a burden that is off by orders of magnitude.
CELLS_PER_GDW = 5.0e11
AVOGADRO = 6.02214076e23


def default_parameters() -> list[Parameter]:
    """The kinetic constants, with honest evidence.

    Every one is a population-average figure from the literature applied to
    every gene alike, which is a strong assumption and the reason these are
    tiered where they are. Per-gene rates are exactly the data whose absence
    keeps whole-cell models on small organisms.
    """

    return [
        Parameter(
            "k_transcription_per_s", 0.02, "1/s", Evidence.MEASURED_IN_RELATED,
            source_organism="Escherichia coli",
            source="average transcription initiation rate across genes",
            sigma=0.015,
        ),
        Parameter(
            "k_mrna_decay_per_s", 0.0023, "1/s", Evidence.MEASURED_IN_RELATED,
            source_organism="Escherichia coli",
            source="mRNA half-life ~5 min, genome average", sigma=0.001,
        ),
        Parameter(
            "k_translation_per_s", 0.05, "1/s", Evidence.ESTIMATED,
            source="translation initiation, order of magnitude", sigma=0.04,
        ),
        Parameter(
            "length_aa", 300.0, "residues", Evidence.MEASURED_IN_RELATED,
            source_organism="Escherichia coli",
            source="median protein length", sigma=150.0,
        ),
        Parameter(
            "ATP_PER_PEPTIDE_BOND", ATP_PER_PEPTIDE_BOND, "ATP/bond",
            Evidence.MEASURED_IN_VITRO,
            source="two for tRNA charging, two for elongation",
        ),
        Parameter(
            "CELLS_PER_GDW", CELLS_PER_GDW, "cells/gDW", Evidence.ESTIMATED,
            source="dry mass per cell, order of magnitude", sigma=2.0e11,
        ),
    ]


class ExpressionSubmodel:
    """Stochastic transcription and translation, with the ATP bill."""

    name = "expression:stochastic-transcription-translation"
    formalism = "tau_leaping"
    #: Subcellular process that bridges into the cell via ATP demand.
    #: Alias ``molecular`` still normalises via ``ScaleLayer``.
    level = "subcellular"

    def __init__(
        self,
        specs: list[GeneExpressionSpec] | None = None,
        *,
        proteome_genes: int | None = None,
    ) -> None:
        self._specs = specs or []
        #: Total protein-coding genes in the organism. A metabolic pack carries
        #: only the genes of the pathways it models — 31 here against roughly
        #: 4400 in E. coli — so the proteome it can see is a small fraction of
        #: the one the cell must actually build and pay for.
        #:
        #: Without this the burden is computed over the modelled subset alone
        #: and comes out near zero, which reads as "expression is free" rather
        #: than "we are only looking at 0.7% of the proteome". Scaling is an
        #: extrapolation and is labelled as one in the audit; leaving it unset
        #: reports the honest subset figure instead.
        self.proteome_genes = proteome_genes

    def provides(self) -> frozenset[str]:
        return frozenset(
            {"mrna_counts", "protein_counts", "expression_burden", "atp_demand"}
        )

    def requires(self) -> frozenset[str]:
        return frozenset({"growth_rate"})

    def availability(self) -> tuple[bool, str]:
        if not self._specs:
            return False, "no gene expression specs supplied"
        return True, ""

    def configure(
        self,
        genes: list[str],
        *,
        proteome_genes: int | None = None,
        **overrides: float,
    ) -> "ExpressionSubmodel":
        """Give every gene the same average kinetics.

        Uniform on purpose, and the assumption is the point: per-gene rates are
        the parameters nobody has, so applying an average and *saying so* is
        more honest than a table of invented per-gene values.
        """

        self._specs = [GeneExpressionSpec(gene=gene, **overrides) for gene in genes]
        if proteome_genes is not None:
            self.proteome_genes = proteome_genes
        return self

    # -- steady state ------------------------------------------------------ #

    def steady_state(self, growth_rate_per_h: float) -> ExpressionState:
        """Analytic steady state, and the ATP demand it implies."""

        if growth_rate_per_h <= 0.0:
            return ExpressionState(converged=False)

        mrna = {spec.gene: spec.steady_state_mrna() for spec in self._specs}
        protein = {
            spec.gene: spec.steady_state_protein(growth_rate_per_h)
            for spec in self._specs
        }

        # Synthesis flux must replace what dilution removes, at steady state.
        dilution_per_s = growth_rate_per_h / SECONDS_PER_HOUR
        bonds_per_s = sum(
            protein[spec.gene] * dilution_per_s * spec.length_aa
            for spec in self._specs
        )
        scale = 1.0
        if self.proteome_genes and self._specs:
            scale = max(1.0, self.proteome_genes / len(self._specs))

        atp_per_s_per_cell = bonds_per_s * ATP_PER_PEPTIDE_BOND * scale
        # counts/s/cell -> mmol/gDW/h
        atp_mmol_gdw_h = (
            atp_per_s_per_cell * CELLS_PER_GDW / AVOGADRO * 1000.0 * SECONDS_PER_HOUR
        )

        return ExpressionState(
            mrna=mrna,
            protein=protein,
            atp_demand_mmol_gdw_h=atp_mmol_gdw_h,
            total_protein=sum(protein.values()) * scale,
            proteome_scale=scale,
            converged=True,
        )

    # -- stochastic -------------------------------------------------------- #

    def simulate(
        self,
        growth_rate_per_h: float,
        *,
        duration_s: float = 3600.0,
        tau_s: float = 1.0,
        seed: int = 0,
    ) -> dict[str, np.ndarray]:
        """Tau-leaping trajectory, for the noise the steady state cannot show.

        Poisson draws per interval rather than exact Gillespie: with thousands
        of protein copies the exact method spends its entire budget on
        individual translation events, and tau-leaping is accurate wherever
        the propensities are roughly constant across the interval.
        """

        rng = np.random.default_rng(seed)
        dilution = growth_rate_per_h / SECONDS_PER_HOUR
        steps = max(1, int(duration_s / tau_s))
        genes = [spec.gene for spec in self._specs]
        mrna = np.zeros(len(genes))
        protein = np.zeros(len(genes))

        mrna_trace = np.zeros((steps, len(genes)))
        protein_trace = np.zeros((steps, len(genes)))

        k_tx = np.array([s.k_transcription_per_s for s in self._specs])
        k_dm = np.array([s.k_mrna_decay_per_s for s in self._specs])
        k_tl = np.array([s.k_translation_per_s for s in self._specs])
        k_dp = np.array([s.k_protein_decay_per_s for s in self._specs]) + dilution

        for step in range(steps):
            made = rng.poisson(k_tx * tau_s)
            lost = rng.poisson(np.clip(k_dm * mrna * tau_s, 0.0, None))
            mrna = np.clip(mrna + made - lost, 0.0, None)

            translated = rng.poisson(np.clip(k_tl * mrna * tau_s, 0.0, None))
            degraded = rng.poisson(np.clip(k_dp * protein * tau_s, 0.0, None))
            protein = np.clip(protein + translated - degraded, 0.0, None)

            mrna_trace[step] = mrna
            protein_trace[step] = protein

        return {
            "times_s": np.arange(steps) * tau_s,
            "mrna": mrna_trace,
            "protein": protein_trace,
            "genes": np.array(genes),
        }

    def audit(self) -> EvidenceAudit:
        parameters = default_parameters()
        if self.proteome_genes:
            parameters.append(
                Parameter(
                    "proteome_genes", float(self.proteome_genes), "genes",
                    Evidence.ASSUMED,
                    source=(
                        "whole-proteome burden extrapolated from the modelled "
                        f"subset of {len(self._specs)} genes"
                    ),
                )
            )
        return EvidenceAudit(result="expression_burden", parameters=parameters)
