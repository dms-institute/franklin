"""Flux variability: how much freedom the network has at its optimum.

A single flux-balance solution is one point on what is usually a whole face of
optimal solutions. Reporting it as *the* flux distribution overstates what the
model knows — many reactions can carry very different fluxes with identical
growth, and the solver's choice among them is arbitrary.

For each reaction, this finds the minimum and maximum flux consistent with
growth at (or near) the optimum. The width of that interval is the honest
statement of what the model determines.

The classification it yields is what makes it useful for design: a reaction
pinned to a single value is load-bearing, one free to vary is not, and one
forced to zero is dead weight in this condition. Those are three different
engineering objects, and a single solution vector conflates them.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from ..data.pack import DataPack
from ..submodels.metabolism import MetabolismSubmodel

#: Fraction of optimal growth the network must retain while flux is varied.
#: Slightly below 1.0 because insisting on exact optimality makes the result
#: sensitive to solver tolerance rather than to biology.
DEFAULT_OPTIMALITY = 0.99


@dataclass(slots=True)
class FluxRange:
    reaction: str
    minimum: float
    maximum: float
    subsystem: str = ""

    def width(self) -> float:
        return self.maximum - self.minimum

    def classify(self) -> str:
        if abs(self.maximum) < 1e-7 and abs(self.minimum) < 1e-7:
            return "blocked"
        if self.width() < 1e-6:
            return "fixed"
        if self.minimum > 1e-7 or self.maximum < -1e-7:
            return "essential_flexible"
        return "flexible"

    def as_dict(self) -> dict[str, Any]:
        return {
            "reaction": self.reaction,
            "minimum": round(self.minimum, 6),
            "maximum": round(self.maximum, 6),
            "width": round(self.width(), 6),
            "class": self.classify(),
            "subsystem": self.subsystem,
        }


@dataclass(slots=True)
class VariabilityReport:
    optimum: float
    optimality_fraction: float
    ranges: list[FluxRange] = field(default_factory=list)

    def by_class(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for item in self.ranges:
            out.setdefault(item.classify(), []).append(item.reaction)
        return {key: sorted(value) for key, value in sorted(out.items())}

    def verdict(self) -> str:
        classes = self.by_class()
        return (
            f"{len(classes.get('fixed', []))} reactions are pinned by the "
            f"optimum, {len(classes.get('essential_flexible', []))} must carry "
            f"flux but may vary, {len(classes.get('flexible', []))} are free, "
            f"and {len(classes.get('blocked', []))} cannot carry flux at all"
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "optimum": round(self.optimum, 6),
            "optimality_fraction": self.optimality_fraction,
            "n_reactions": len(self.ranges),
            "by_class": self.by_class(),
            "verdict": self.verdict(),
            "ranges": [item.as_dict() for item in self.ranges],
        }


def flux_variability(
    pack: DataPack,
    *,
    submodel: MetabolismSubmodel | None = None,
    optimality_fraction: float = DEFAULT_OPTIMALITY,
) -> VariabilityReport:
    """Minimum and maximum flux per reaction at near-optimal growth."""

    engine = submodel or MetabolismSubmodel()
    optimum = engine.solve(pack).objective_value
    if optimum <= 0.0:
        raise RuntimeError("no growth; flux variability is undefined")

    floor = optimality_fraction * optimum
    ranges: list[FluxRange] = []

    for reaction in pack.reactions:
        bounds: list[float] = []
        for direction in (-1.0, 1.0):
            probe = copy.deepcopy(pack)
            # Hold growth near its optimum, then optimise the reaction itself.
            objective = probe.reaction(probe.objective)
            objective.lower_bound = floor
            target = probe.reaction(reaction.id)
            probe.objective = reaction.id
            # Flip the sense by flipping the reaction's own coefficient view:
            # minimising is maximising the negation, and the solver only
            # maximises.
            if direction < 0:
                flipped = {k: -v for k, v in target.metabolites.items()}
                target.metabolites = flipped
                target.lower_bound, target.upper_bound = (
                    -reaction.upper_bound,
                    -reaction.lower_bound,
                )
            solution = engine.solve(probe, audit=False)
            value = solution.objective_value if solution.feasible else 0.0
            bounds.append(direction * value)

        ranges.append(
            FluxRange(
                reaction=reaction.id,
                minimum=min(bounds),
                maximum=max(bounds),
                subsystem=reaction.subsystem,
            )
        )

    return VariabilityReport(
        optimum=optimum, optimality_fraction=optimality_fraction, ranges=ranges
    )
