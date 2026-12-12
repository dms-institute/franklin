"""Growth across conditions: the validation battery beyond gene essentiality.

Essentiality tests the network's topology — which routes are load-bearing. It
says almost nothing about whether the *quantities* are right, because a knockout
call is binary and survives large errors in yield.

Growth across carbon sources and oxygen availability tests the numbers. A model
can pass essentiality comprehensively and still be wrong about every rate, and
a condition campaign is what separates those cases.

Predictions are reported as a phenotype table with the same diagnostic
discipline used for essentiality: false positives and false negatives mean
different things and are reported separately, because collapsing them into an
accuracy discards the direction of the error.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from ..data.pack import DataPack
from ..submodels.metabolism import MetabolismSubmodel


@dataclass(slots=True)
class Condition:
    """One medium and atmosphere."""

    name: str
    bounds: dict[str, tuple[float, float]]
    known_growth: bool | None = None
    known_rate_per_h: float | None = None
    notes: str = ""

    def apply(self, pack: DataPack) -> DataPack:
        variant = copy.deepcopy(pack)
        for reaction_id, (low, high) in self.bounds.items():
            try:
                reaction = variant.reaction(reaction_id)
            except KeyError:
                continue
            reaction.lower_bound, reaction.upper_bound = low, high
        return variant

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "bounds": {k: list(v) for k, v in self.bounds.items()},
            "known_growth": self.known_growth,
            "known_rate_per_h": self.known_rate_per_h,
            "notes": self.notes,
        }


def standard_conditions() -> list[Condition]:
    """Conditions the reduced pack can actually express.

    Deliberately limited to what the network supports. Declaring an acetate or
    glycerol medium a reduced glycolysis-and-TCA pack has no uptake route for
    would generate confident false predictions about media it cannot represent
    at all.
    """

    return [
        Condition("glucose aerobic", {"EX_glc": (0.0, 10.0), "EX_o2": (0.0, 1000.0)},
                  known_growth=True, known_rate_per_h=0.9,
                  notes="reference condition"),
        Condition("glucose limited", {"EX_glc": (0.0, 3.0), "EX_o2": (0.0, 1000.0)},
                  known_growth=True, known_rate_per_h=0.3),
        Condition("glucose anaerobic", {"EX_glc": (0.0, 10.0), "EX_o2": (0.0, 0.0)},
                  known_growth=True, known_rate_per_h=0.4,
                  notes="fermentative; lower yield"),
        Condition("no carbon", {"EX_glc": (0.0, 0.0), "EX_o2": (0.0, 1000.0)},
                  known_growth=False, notes="negative control"),
        Condition("no nitrogen", {"EX_glc": (0.0, 10.0), "EX_nh4": (0.0, 0.0)},
                  known_growth=False, notes="negative control"),
    ]


@dataclass(slots=True)
class ConditionResult:
    condition: str
    predicted_rate_per_h: float
    predicted_growth: bool
    known_growth: bool | None
    known_rate_per_h: float | None

    def qualitative_correct(self) -> bool | None:
        if self.known_growth is None:
            return None
        return self.predicted_growth == self.known_growth

    def rate_error(self) -> float | None:
        if self.known_rate_per_h is None or self.known_rate_per_h <= 0:
            return None
        return abs(self.predicted_rate_per_h - self.known_rate_per_h) / self.known_rate_per_h

    def as_dict(self) -> dict[str, Any]:
        return {
            "condition": self.condition,
            "predicted_rate_per_h": round(self.predicted_rate_per_h, 4),
            "predicted_growth": self.predicted_growth,
            "known_growth": self.known_growth,
            "known_rate_per_h": self.known_rate_per_h,
            "qualitative_correct": self.qualitative_correct(),
            "rate_relative_error": (
                None if self.rate_error() is None else round(self.rate_error(), 3)
            ),
        }


@dataclass(slots=True)
class CampaignReport:
    results: list[ConditionResult] = field(default_factory=list)

    def confusion(self) -> dict[str, int]:
        matrix = {"tp": 0, "tn": 0, "fp": 0, "fn": 0}
        for row in self.results:
            if row.known_growth is None:
                continue
            if row.predicted_growth and row.known_growth:
                matrix["tp"] += 1
            elif not row.predicted_growth and not row.known_growth:
                matrix["tn"] += 1
            elif row.predicted_growth and not row.known_growth:
                matrix["fp"] += 1
            else:
                matrix["fn"] += 1
        return matrix

    def qualitative_accuracy(self) -> float:
        scored = [r for r in self.results if r.qualitative_correct() is not None]
        if not scored:
            return 0.0
        return sum(1 for r in scored if r.qualitative_correct()) / len(scored)

    def median_rate_error(self) -> float | None:
        errors = sorted(r.rate_error() for r in self.results if r.rate_error() is not None)
        if not errors:
            return None
        mid = len(errors) // 2
        return errors[mid] if len(errors) % 2 else 0.5 * (errors[mid - 1] + errors[mid])

    def diagnosis(self) -> list[str]:
        notes: list[str] = []
        matrix = self.confusion()
        if matrix["fp"]:
            notes.append(
                f"{matrix['fp']} condition(s) predicted to grow that do not: the "
                "network has a route it should not, or a bound is too loose"
            )
        if matrix["fn"]:
            notes.append(
                f"{matrix['fn']} condition(s) predicted dead that grow: a pathway "
                "is missing from the pack"
            )
        error = self.median_rate_error()
        if error is not None and error > 0.5:
            notes.append(
                f"median rate error {error * 100:.0f}%: topology may be right "
                "while the quantities are not — essentiality would not catch this"
            )
        if not notes:
            notes.append("qualitative calls and rates both within tolerance")
        return notes

    def as_dict(self) -> dict[str, Any]:
        return {
            "n_conditions": len(self.results),
            "confusion": self.confusion(),
            "qualitative_accuracy": round(self.qualitative_accuracy(), 3),
            "median_rate_relative_error": (
                None if self.median_rate_error() is None
                else round(self.median_rate_error(), 3)
            ),
            "diagnosis": self.diagnosis(),
            "results": [r.as_dict() for r in self.results],
        }


def run_campaign(
    pack: DataPack,
    conditions: list[Condition] | None = None,
    *,
    submodel: MetabolismSubmodel | None = None,
    allocation: Any | None = None,
    growth_threshold: float = 1e-3,
) -> CampaignReport:
    """Predict growth in every condition and score against what is known."""

    engine = submodel or MetabolismSubmodel()
    results = []
    for condition in conditions or standard_conditions():
        variant = condition.apply(pack)
        solution = engine.solve(variant, allocation=allocation, audit=False)
        rate = solution.objective_value if solution.feasible else 0.0
        results.append(
            ConditionResult(
                condition=condition.name,
                predicted_rate_per_h=rate,
                predicted_growth=rate > growth_threshold,
                known_growth=condition.known_growth,
                known_rate_per_h=condition.known_rate_per_h,
            )
        )
    return CampaignReport(results=results)
