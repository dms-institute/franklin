"""Gene essentiality: the prediction that makes a metabolic model falsifiable.

Knock out each gene, disable the reactions its rule no longer permits, re-solve,
and ask whether growth survives. Every call is checkable against experimental
screens, and — crucially — against data the model was not built from. That is
what makes essentiality the standard validation for constraint-based models
rather than a demonstration.

Two things this reports that a bare accuracy figure does not.

**The confusion matrix, not the score.** False negatives and false positives
mean different things. Predicting essential-but-actually-dispensable usually
means the model is missing a bypass; predicting dispensable-but-actually-
essential usually means the gene does something outside metabolism. Collapsing
them into one percentage discards the diagnosis.

**The evidence each call rests on.** A confident essentiality prediction
standing on flux bounds borrowed from another genus is a different object from
one standing on measurements, and the audit says which.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..core.provenance import Evidence, EvidenceAudit
from ..data.pack import DataPack
from ..submodels.metabolism import GROWTH_EPSILON, MetabolismSubmodel


@dataclass(slots=True)
class GeneCall:
    """One knockout prediction."""

    gene: str
    wild_type_growth: float
    knockout_growth: float
    predicted_essential: bool
    known_essential: bool | None = None
    audit: EvidenceAudit | None = None

    def growth_ratio(self) -> float:
        if self.wild_type_growth <= 0.0:
            return 0.0
        return self.knockout_growth / self.wild_type_growth

    def correct(self) -> bool | None:
        if self.known_essential is None:
            return None
        return self.predicted_essential == self.known_essential

    def as_dict(self) -> dict[str, Any]:
        return {
            "gene": self.gene,
            "knockout_growth": round(self.knockout_growth, 6),
            "growth_ratio": round(self.growth_ratio(), 4),
            "predicted_essential": self.predicted_essential,
            "known_essential": self.known_essential,
            "correct": self.correct(),
            "weakest_evidence": (
                self.audit.weakest().name if self.audit else None
            ),
            "borrowed_from": list(self.audit.borrowed()) if self.audit else [],
        }


@dataclass(slots=True)
class EssentialityReport:
    calls: list[GeneCall] = field(default_factory=list)
    wild_type_growth: float = 0.0

    def scored(self) -> list[GeneCall]:
        return [item for item in self.calls if item.known_essential is not None]

    def confusion(self) -> dict[str, int]:
        matrix = {"tp": 0, "tn": 0, "fp": 0, "fn": 0}
        for call in self.scored():
            if call.predicted_essential and call.known_essential:
                matrix["tp"] += 1
            elif not call.predicted_essential and not call.known_essential:
                matrix["tn"] += 1
            elif call.predicted_essential and not call.known_essential:
                matrix["fp"] += 1
            else:
                matrix["fn"] += 1
        return matrix

    def accuracy(self) -> float:
        scored = self.scored()
        if not scored:
            return 0.0
        return sum(1 for item in scored if item.correct()) / len(scored)

    def diagnosis(self) -> list[str]:
        """What the errors say about the model, rather than how many there are."""

        matrix = self.confusion()
        notes: list[str] = []
        if matrix["fp"]:
            genes = [
                c.gene for c in self.scored()
                if c.predicted_essential and not c.known_essential
            ]
            notes.append(
                f"{matrix['fp']} predicted essential but known dispensable "
                f"({', '.join(genes[:6])}): the network is probably missing a "
                "bypass or isozyme these organisms actually have"
            )
        if matrix["fn"]:
            genes = [
                c.gene for c in self.scored()
                if not c.predicted_essential and c.known_essential
            ]
            notes.append(
                f"{matrix['fn']} predicted dispensable but known essential "
                f"({', '.join(genes[:6])}): these likely matter for reasons "
                "outside metabolism, which a flux model cannot see"
            )
        if not notes:
            notes.append("no disagreements against the scored set")
        return notes

    def evidence_profile(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for call in self.calls:
            if call.audit:
                key = call.audit.weakest().name
                counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items()))

    def weakly_supported(self) -> list[str]:
        """Calls resting on estimated or assumed parameters."""

        return [
            call.gene
            for call in self.calls
            if call.audit and call.audit.weakest() >= Evidence.ESTIMATED
        ]

    def as_dict(self) -> dict[str, Any]:
        return {
            "wild_type_growth": round(self.wild_type_growth, 6),
            "n_genes": len(self.calls),
            "n_scored": len(self.scored()),
            "n_predicted_essential": sum(
                1 for c in self.calls if c.predicted_essential
            ),
            "confusion": self.confusion(),
            "accuracy": round(self.accuracy(), 4),
            "diagnosis": self.diagnosis(),
            "evidence_profile": self.evidence_profile(),
            "n_weakly_supported": len(self.weakly_supported()),
            "calls": [c.as_dict() for c in self.calls],
        }


def screen(
    pack: DataPack,
    *,
    submodel: MetabolismSubmodel | None = None,
    growth_threshold: float = 0.01,
) -> EssentialityReport:
    """Single-gene knockouts across every gene in the pack.

    ``growth_threshold`` is the fraction of wild-type growth below which a
    knockout counts as lethal. Not zero: a strain growing at 1% of wild type is
    dead in any competitive setting, and using exact zero would classify
    severely impaired mutants as viable.
    """

    engine = submodel or MetabolismSubmodel()
    wild_type = engine.solve(pack)
    if not wild_type.growing():
        raise RuntimeError(
            f"wild type does not grow (objective {wild_type.objective_value:.3g}); "
            "fix the pack before screening knockouts"
        )

    calls: list[GeneCall] = []
    for gene in pack.gene_ids():
        solution = engine.solve(pack, knockouts={gene})
        growth = solution.objective_value if solution.feasible else 0.0
        ratio = growth / wild_type.objective_value
        calls.append(
            GeneCall(
                gene=gene,
                wild_type_growth=wild_type.objective_value,
                knockout_growth=growth,
                predicted_essential=(
                    ratio < growth_threshold or growth <= GROWTH_EPSILON
                ),
                known_essential=pack.known_essential.get(gene),
                audit=solution.audit,
            )
        )

    return EssentialityReport(calls=calls, wild_type_growth=wild_type.objective_value)
