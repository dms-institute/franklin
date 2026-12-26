"""Autonomous optimisation over the design space, and the loop around reality.

Sections 10 and 11. Two things live here because they are the same machine
viewed from different ends: the optimiser proposes changes and measures the
result, and the reality loop compares what it predicted against what actually
happened and updates the model that made the prediction.

The optimiser deliberately spends its budget in a particular shape. Expensive
levels evaluate a handful of points; those points train a surrogate; the
surrogate ranks hundreds of candidates; only the best few go back down the
ladder for a real evaluation. That is the whole reason the ladder exists, and
it is measured rather than assumed — :class:`OptimisationResult` reports how
many evaluations happened at each level.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from ..core.provenance import Provenance, Quantity
from ..core.system import NanoSystem


@dataclass(slots=True)
class DesignSpace:
    """Named continuous parameters and the bounds they may move within."""

    bounds: dict[str, tuple[float, float]]
    #: Applies a design point to a system, returning the modified system.
    apply: Callable[[NanoSystem, dict[str, float]], NanoSystem]

    def clip(self, design: dict[str, float]) -> dict[str, float]:
        return {
            key: float(np.clip(value, *self.bounds[key]))
            for key, value in design.items()
            if key in self.bounds
        }

    def sample(self, rng: np.random.Generator, count: int) -> list[dict[str, float]]:
        """Latin-hypercube sample, so a small budget still covers the space.

        Uniform random sampling of six points in four dimensions leaves large
        regions unvisited by luck alone, and the surrogate trained on it
        inherits the gap.
        """

        keys = list(self.bounds)
        cuts = np.stack(
            [rng.permutation(count) for _ in keys], axis=1
        ).astype(float)
        jitter = rng.random((count, len(keys)))
        unit = (cuts + jitter) / count
        points = []
        for row in unit:
            points.append(
                {
                    key: float(low + value * (high - low))
                    for key, value, (low, high) in zip(
                        keys, row, [self.bounds[k] for k in keys]
                    )
                }
            )
        return points


@dataclass(slots=True)
class OptimisationResult:
    best_design: dict[str, float]
    best_score: float
    baseline_design: dict[str, float]
    baseline_score: float
    history: list[dict[str, Any]] = field(default_factory=list)
    evaluations_by_level: dict[str, int] = field(default_factory=dict)
    wall_clock_s: float = 0.0
    improved: bool = False
    verified: bool = False
    verification: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        finite = math.isfinite(self.baseline_score) and math.isfinite(self.best_score)
        return {
            "baseline_design": self.baseline_design,
            "baseline_score": self.baseline_score if math.isfinite(self.baseline_score) else None,
            "baseline_valid": math.isfinite(self.baseline_score),
            "best_design": self.best_design,
            "best_score": self.best_score if math.isfinite(self.best_score) else None,
            # Only rows that were actually evaluations. The history also holds
            # bookkeeping entries (a skipped surrogate fit, for one), and
            # defaulting those to "valid" inflated the count by one — enough to
            # make the tally disagree with the number of points the surrogate
            # said it had, which is exactly the sort of small lie that wastes
            # an afternoon.
            "valid_evaluations": sum(
                1 for row in self.history if row.get("valid") is True
            ),
            "rejected_evaluations": sum(
                1 for row in self.history if row.get("valid") is False
            ),
            "relative_gain": (
                (self.best_score - self.baseline_score) / abs(self.baseline_score)
                if finite and self.baseline_score
                else None
            ),
            "improved": self.improved,
            "verified": self.verified,
            "verification": self.verification,
            "evaluations_by_level": dict(self.evaluations_by_level),
            "wall_clock_s": round(self.wall_clock_s, 2),
            "history": self.history,
        }


def optimise(
    system: NanoSystem,
    space: DesignSpace,
    objective: Callable[[NanoSystem], tuple[float, dict[str, float]]],
    *,
    baseline: dict[str, float],
    expensive_budget: int = 8,
    surrogate_candidates: int = 400,
    verify_top: int = 2,
    seed: int = 0,
) -> OptimisationResult:
    """Search the design space, then verify the winner at full fidelity.

    ``objective`` evaluates one system and returns ``(score, metrics)``. The
    metrics feed the surrogate, so it learns every observable at once rather
    than only the scalar being maximised.

    The verification step is the one that must not be skipped. A surrogate's
    ranking is a hypothesis; reporting its optimum as an improvement without
    running the expensive level on it is how a design-space search produces a
    number nobody can reproduce.
    """

    from ..simulation.surrogate import absent

    try:
        from ..simulation.surrogate.model import MIN_TRAINING_POINTS, SurrogateStore
    except ModuleNotFoundError as exc:
        if not absent.is_missing(exc):
            raise
        # Refuse before spending the expensive budget. Without a surrogate this
        # would be random search reported as an optimisation.
        raise RuntimeError(f"optimise cannot run: {absent.REASON}") from exc

    started = time.perf_counter()
    rng = np.random.default_rng(seed)
    store = SurrogateStore()
    history: list[dict[str, Any]] = []
    counts = {"expensive": 0, "surrogate": 0, "verification": 0}

    def evaluate(design: dict[str, float], stage: str) -> tuple[float, dict[str, float]]:
        candidate = space.apply(system, design)
        score, metrics = objective(candidate)
        counts[stage] = counts.get(stage, 0) + 1
        # An invalid evaluation is not a data point. Objectives signal "this
        # measurement is not trustworthy" with a non-finite score — an unstable
        # integrator, say — and feeding that to the surrogate poisons the fit
        # through the training set's mean and standard deviation, so every
        # subsequent prediction comes back NaN and the search silently stops
        # searching. Kept in the history, excluded from training.
        valid = math.isfinite(score)
        if valid:
            store.observe(design, {**metrics, "objective": score})
        history.append(
            {
                "stage": stage,
                "design": dict(design),
                "score": score if valid else None,
                "valid": valid,
                **metrics,
            }
        )
        return score, metrics

    baseline_design = space.clip(baseline)
    baseline_score, _ = evaluate(baseline_design, "expensive")

    # Explore at full fidelity, enough points to fit a surrogate at all —
    # counting the ones that will be *thrown away*. A first run budgeted
    # exactly MIN_TRAINING_POINTS samples, had three rejected as unstable, and
    # finished one point short of being able to train a surrogate at all: the
    # entire Level 5 stage was skipped and the search degenerated into random
    # exploration. Budget for a rejection rate rather than assuming none.
    explore = max(expensive_budget - 1, 2 * MIN_TRAINING_POINTS)
    best_design, best_score = baseline_design, baseline_score
    for point in space.sample(rng, explore):
        design = space.clip(point)
        score, _ = evaluate(design, "expensive")
        if score > best_score:
            best_design, best_score = design, score

    # Rank a large candidate set on the surrogate, which costs a matrix
    # multiply per point instead of a particle integration.
    proposals: list[tuple[float, float, dict[str, float]]] = []
    try:
        surrogate = store.train("objective", seed=seed)
        for point in space.sample(rng, surrogate_candidates):
            design = space.clip(point)
            mean, sigma = surrogate.predict(design)
            counts["surrogate"] += 1
            # Optimistic ranking: a candidate the surrogate is unsure about is
            # worth a real evaluation, because that is where it learns most.
            proposals.append((mean + sigma, mean, design))
        proposals.sort(key=lambda row: row[0], reverse=True)
    except ValueError as exc:
        history.append({"stage": "surrogate", "skipped": str(exc)})

    # Verify the surrogate's top picks at full fidelity.
    verified_best = best_score
    verified_design = best_design
    for _, predicted, design in proposals[:verify_top]:
        score, _ = evaluate(design, "verification")
        history[-1]["surrogate_predicted"] = predicted
        if score > verified_best:
            verified_best, verified_design = score, design

    improved = verified_best > baseline_score
    return OptimisationResult(
        best_design=verified_design,
        best_score=verified_best,
        baseline_design=baseline_design,
        baseline_score=baseline_score,
        history=history,
        evaluations_by_level=counts,
        wall_clock_s=time.perf_counter() - started,
        improved=improved,
        verified=bool(proposals),
        verification={
            "surrogate_candidates_ranked": counts.get("surrogate", 0),
            "full_fidelity_evaluations": counts.get("expensive", 0)
            + counts.get("verification", 0),
        },
    )


@dataclass(slots=True)
class RealityLoop:
    """Predict, measure, compare, identify, update — with a memory.

    Holds the identification history so the verdict about whether the *model
    class* is wrong can be computed across cycles rather than within one.
    """

    state: Any = None

    def __post_init__(self) -> None:
        from ..system_identification.identify import IdentificationState

        if self.state is None:
            self.state = IdentificationState()

    def cycle(
        self,
        *,
        predicted: Quantity,
        observed: Quantity,
        observable: str,
        residual: np.ndarray,
        parameters: dict[str, float],
        error: float,
    ) -> dict[str, Any]:
        """One turn of the loop."""

        from ..system_identification.identify import compare, residual_whiteness

        comparison = compare(predicted, observed, observable)
        whiteness = residual_whiteness(residual)
        self.state.record(parameters, error, whiteness)
        return {
            "comparison": comparison.as_dict(),
            "whiteness": round(whiteness, 4),
            "verdict": self.state.verdict(),
        }

    def can_validate(self, observed: Quantity) -> tuple[bool, str]:
        """Whether this loop has anything real to correct against."""

        if observed.provenance is not Provenance.MEASURED:
            return False, (
                f"observation is {observed.provenance.value!r}, not measured; "
                "without an instrument this loop compares the simulator with "
                "itself and will report agreement forever"
            )
        return True, ""
