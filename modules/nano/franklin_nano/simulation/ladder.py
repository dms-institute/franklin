"""The Level 0-5 ladder and the planner that chooses across it.

This is the module's spine. Without it Nano is an invitation to simulate all of
physics, which is not a project anyone finishes. With it, a question is
answered by the *cheapest adequate* chain of levels, and the expensive physics
is invoked only where something genuinely depends on it.

Two things about the ladder are easy to get wrong.

**Level index is depth, not cost.** Level 0 (electronic) is the most expensive
and Level 5 (surrogate) the cheapest. "Go up the ladder" means "get cheaper and
more abstract". So selection is never "pick the highest level that works" — it
is a search over a dependency graph where the cheap levels have *preconditions*
that only the expensive ones can supply.

**A level is a supplier, not a stage.** Backends declare what observables they
produce and which they need first. The planner chains them backwards from the
question. That is what makes the spec's two examples fall out of one mechanism:
a concentration sweep resolves to particle -> reduced -> benchmark because
nothing in that chain needs electrons, while "why does this junction switch"
resolves down to the electronic level because the observable it asks for is
only ever produced there.

Overkill is charged for explicitly. A backend that would answer to 0.1% when
the question asked for 10% pays a cost multiplier per decade of excess
precision, so rigour nobody requested loses to an answer that closes the
decision.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Protocol, runtime_checkable

from ..core.question import Question
from ..core.system import NanoSystem


class Level(IntEnum):
    """Depth of physical description. Lower index = deeper = more expensive."""

    ELECTRONIC = 0
    ATOMISTIC = 1
    PARTICLE = 2
    CONTINUUM = 3
    REDUCED = 4
    SURROGATE = 5

    @property
    def label(self) -> str:
        return {
            Level.ELECTRONIC: "electronic structure",
            Level.ATOMISTIC: "atomistic / molecular dynamics",
            Level.PARTICLE: "particle / mesoscale",
            Level.CONTINUUM: "continuum multiphysics",
            Level.REDUCED: "reduced dynamical model",
            Level.SURROGATE: "learned surrogate",
        }[self]


#: Cost charged per decade of precision beyond what the question asked for.
#: At 1.0, an answer ten times tighter than the tolerance is priced as if it
#: took twice as long. High enough to break ties against gratuitous fidelity,
#: low enough that it never outweighs a genuine order-of-magnitude cost gap.
OVERKILL_PENALTY = 1.0


@runtime_checkable
class Backend(Protocol):
    """One rung. Adapters front external engines; none of this is a solver."""

    level: Level
    name: str

    def produces(self) -> frozenset[str]:
        """Observables this backend can compute."""

    def requires(self) -> frozenset[str]:
        """Observables that must already exist before this backend can run."""

    def availability(self) -> tuple[bool, str]:
        """``(available, reason_if_not)``.

        A backend fronting an external engine reports unavailable when that
        engine is absent. It must never substitute a cheaper approximation
        under its own name — an unavailable level makes a plan unsatisfiable,
        and that is the honest result.
        """

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        """Estimated wall-clock for this system at this question's tolerance."""

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        """Relative uncertainty this backend would achieve on the observable."""

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        """Compute the observables, given upstream results in ``inputs``."""


@dataclass(frozen=True, slots=True)
class Step:
    """One backend invocation inside a plan."""

    backend: str
    level: Level
    produces: tuple[str, ...]
    cost_seconds: float
    expected_sigma: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "level": int(self.level),
            "level_label": self.level.label,
            "produces": list(self.produces),
            "cost_seconds": round(self.cost_seconds, 4),
            "expected_sigma": self.expected_sigma,
        }


@dataclass(frozen=True, slots=True)
class Plan:
    """An ordered chain of steps that answers a question, or an explanation."""

    question: Question
    steps: tuple[Step, ...]
    satisfiable: bool
    total_cost_seconds: float
    achieved_sigma: float
    #: Cost including the overkill charge — what the search actually minimised.
    charged_cost: float = 0.0
    within_budget: bool = True
    within_tolerance: bool = True
    reason: str = ""
    rejected: tuple[str, ...] = ()

    def levels(self) -> tuple[Level, ...]:
        return tuple(step.level for step in self.steps)

    def describe(self) -> str:
        if not self.satisfiable:
            return f"unsatisfiable: {self.reason}"
        chain = " -> ".join(f"L{int(s.level)} {s.backend}" for s in self.steps)
        return (
            f"{chain}  [{self.total_cost_seconds:.2f} s, "
            f"sigma {self.achieved_sigma:.3f} vs tolerance "
            f"{self.question.tolerance:.3f}]"
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "observable": self.question.observable,
            "tolerance": self.question.tolerance,
            "budget_seconds": self.question.budget_seconds,
            "satisfiable": self.satisfiable,
            "steps": [step.as_dict() for step in self.steps],
            "total_cost_seconds": round(self.total_cost_seconds, 4),
            "charged_cost": round(self.charged_cost, 4),
            "achieved_sigma": self.achieved_sigma,
            "within_budget": self.within_budget,
            "within_tolerance": self.within_tolerance,
            "reason": self.reason,
            "rejected": list(self.rejected),
        }


class Ladder:
    """A registry of backends and the planner over them."""

    def __init__(self, backends: list[Backend] | None = None) -> None:
        self._backends: list[Backend] = list(backends or [])

    def register(self, backend: Backend) -> None:
        self._backends.append(backend)

    def backends(self) -> tuple[Backend, ...]:
        return tuple(self._backends)

    def providers_of(self, observable: str) -> list[Backend]:
        return [b for b in self._backends if observable in b.produces()]

    # -- planning ------------------------------------------------------- #

    def plan(
        self,
        system: NanoSystem,
        question: Question,
        *,
        have: frozenset[str] = frozenset(),
    ) -> Plan:
        """Resolve a question into the cheapest adequate chain of backends.

        ``have`` names observables already known — measured values, or results
        carried over from an earlier plan. Anything in it is free, which is how
        an experiment that has already produced a conductivity stops the
        planner from re-deriving one.
        """

        rejected: list[str] = []
        # Adequacy is a filter, not a footnote. Ranking every candidate on
        # charged cost alone let a backend that could not reach the requested
        # tolerance win simply by being cheap — "cheapest adequate" collapses
        # to "cheapest", which is the one behaviour this planner exists to
        # avoid. Feasible candidates compete on cost; the infeasible ones are
        # only consulted when nothing can meet the tolerance at all, and then
        # the most accurate wins and the plan says it fell short.
        feasible: list[tuple[float, list[Step], float]] = []
        infeasible: list[tuple[float, list[Step], float]] = []

        for backend in self.providers_of(question.observable):
            available, why = backend.availability()
            if not available:
                rejected.append(f"{backend.name}: {why}")
                continue
            resolved = self._resolve(
                backend, system, question, have, seen=frozenset()
            )
            if resolved is None:
                rejected.append(
                    f"{backend.name}: needs "
                    f"{sorted(backend.requires() - have)} which nothing available produces"
                )
                continue
            steps, cost = resolved
            sigma = backend.expected_sigma(system, question)
            charged = cost * (
                1.0 + OVERKILL_PENALTY * question.overkill_decades(sigma)
            )
            if sigma <= question.tolerance:
                feasible.append((charged, steps, sigma))
            else:
                infeasible.append((charged, steps, sigma))
                rejected.append(
                    f"{backend.name}: reaches sigma {sigma:.3f}, coarser than the "
                    f"{question.tolerance:.3f} asked for"
                )

        if feasible:
            best = min(feasible, key=lambda row: row[0])
        elif infeasible:
            # Nothing is adequate; the most accurate available is the honest
            # fallback, reported as falling short rather than passed off.
            best = min(infeasible, key=lambda row: row[2])
        else:
            best = None

        if best is None:
            return Plan(
                question=question,
                steps=(),
                satisfiable=False,
                total_cost_seconds=0.0,
                achieved_sigma=math.inf,
                reason=(
                    f"no available backend produces {question.observable!r}"
                    if not self.providers_of(question.observable)
                    else "every backend that produces it is unavailable or unresolvable"
                ),
                rejected=tuple(rejected),
            )

        charged, steps, sigma = best
        total = sum(step.cost_seconds for step in steps)
        within_budget = total <= question.budget_seconds
        within_tolerance = sigma <= question.tolerance
        reason = ""
        if not within_tolerance:
            reason = (
                f"cheapest available chain reaches sigma {sigma:.3f}, "
                f"short of the {question.tolerance:.3f} asked for"
            )
        elif not within_budget:
            reason = (
                f"chain costs {total:.1f} s against a "
                f"{question.budget_seconds:.1f} s budget"
            )
        return Plan(
            question=question,
            steps=tuple(steps),
            satisfiable=True,
            total_cost_seconds=total,
            achieved_sigma=sigma,
            charged_cost=charged,
            within_budget=within_budget,
            within_tolerance=within_tolerance,
            reason=reason,
            rejected=tuple(rejected),
        )

    def _resolve(
        self,
        backend: Backend,
        system: NanoSystem,
        question: Question,
        have: frozenset[str],
        *,
        seen: frozenset[str],
    ) -> tuple[list[Step], float] | None:
        """Backward-chain a backend's prerequisites into an ordered step list.

        ``seen`` carries the backends already on the current path so a cycle in
        the dependency graph terminates instead of recursing forever. A
        surrogate that needs reduced-model output, whose backend in turn could
        be trained from surrogate samples, is exactly such a cycle.
        """

        if backend.name in seen:
            return None
        seen = seen | {backend.name}

        steps: list[Step] = []
        produced = set(have)
        total = 0.0

        for need in sorted(backend.requires() - have):
            if need in produced:
                continue
            sub_best: tuple[float, list[Step]] | None = None
            for supplier in self.providers_of(need):
                available, _ = supplier.availability()
                if not available:
                    continue
                # The prerequisite inherits the budget but is asked at the
                # tolerance the *consumer* needs, not the original question's:
                # a reduced model fitted to 10% data cannot report 1%.
                sub_question = Question(
                    observable=need,
                    tolerance=question.tolerance,
                    budget_seconds=question.budget_seconds,
                    purpose=f"input to {backend.name}",
                )
                sub = self._resolve(
                    supplier, system, sub_question, frozenset(produced), seen=seen
                )
                if sub is None:
                    continue
                sub_steps, sub_cost = sub
                if sub_best is None or sub_cost < sub_best[0]:
                    sub_best = (sub_cost, sub_steps)
            if sub_best is None:
                return None
            sub_cost, sub_steps = sub_best
            for step in sub_steps:
                if step.backend not in {s.backend for s in steps}:
                    steps.append(step)
                    produced.update(step.produces)
            total += sub_cost

        own_cost = backend.cost_seconds(system, question)
        steps.append(
            Step(
                backend=backend.name,
                level=backend.level,
                produces=tuple(sorted(backend.produces())),
                cost_seconds=own_cost,
                expected_sigma=backend.expected_sigma(system, question),
            )
        )
        return steps, total + own_cost

    # -- execution ------------------------------------------------------ #

    def execute(
        self,
        plan: Plan,
        system: NanoSystem,
        *,
        inputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run a plan's steps in order, threading results forward."""

        if not plan.satisfiable:
            raise RuntimeError(f"cannot execute an unsatisfiable plan: {plan.reason}")
        by_name = {b.name: b for b in self._backends}
        results: dict[str, Any] = dict(inputs or {})
        for step in plan.steps:
            backend = by_name[step.backend]
            produced = backend.run(system, plan.question, results)
            results.update(produced)
        return results

    # -- downward reasoning --------------------------------------------- #

    def attribute(
        self, plan: Plan, shortfall: str
    ) -> list[dict[str, Any]]:
        """Which lower-level property to go after when a plan's answer is bad.

        Section 5's downward direction. When a system-level metric disappoints,
        the useful question is not "run everything at higher fidelity" but
        "which upstream quantity is this metric standing on, and what is the
        cheapest level that could change it". This walks the executed chain
        backwards and reports the suppliers in dependency order, deepest last.
        """

        by_name = {b.name: b for b in self._backends}
        chain: list[dict[str, Any]] = []
        for step in reversed(plan.steps):
            backend = by_name[step.backend]
            chain.append(
                {
                    "backend": backend.name,
                    "level": int(backend.level),
                    "level_label": backend.level.label,
                    "supplies": sorted(backend.produces()),
                    "depends_on": sorted(backend.requires()),
                    "cost_seconds": step.cost_seconds,
                    "note": (
                        f"{shortfall} is downstream of these; changing them is "
                        f"what moves it"
                    ),
                }
            )
        return chain


# -- default ladder ----------------------------------------------------- #


def default_ladder() -> Ladder:
    """The ladder as shipped, with every level registered.

    Levels 0 and 1 register as adapters that report unavailable without an
    external engine. They are present so a plan that genuinely needs electronic
    structure says *that*, rather than silently answering from a level that
    cannot see electrons.
    """

    from ..computational_matter.backend import ComputationalMatterBackend
    from .atomistic.adapter import MolecularDynamicsAdapter
    from .continuum.transport import ContinuumTransportBackend
    from .electronic.adapter import ElectronicStructureAdapter
    from .molecular.backend import (
        HybridizationBackend,
        NupackAdapter,
        OxdnaAdapter,
        ReactionNetworkBackend,
        ViennaRnaAdapter,
    )
    from .particle.brownian import ParticleBackend
    from .photophysics.backend import PhotophysicsBackend
    from .reduced.fit import ReducedModelBackend
    from .surrogate import absent

    try:
        from .surrogate.model import SurrogateBackend
    except ModuleNotFoundError as exc:
        if not absent.is_missing(exc):
            raise
        SurrogateBackend = absent.AbsentSurrogate

    return Ladder(
        [
            # Deep rungs behind external engines: unavailable until wired.
            ElectronicStructureAdapter(),
            MolecularDynamicsAdapter(),
            NupackAdapter(),
            ViennaRnaAdapter(),
            OxdnaAdapter(),
            # Implemented rungs. Two families share the ladder without sharing
            # a physics: colloids run through the particle backend, molecular
            # systems through hybridisation and reaction kinetics. A rung is a
            # supplier of observables, which is what lets both sit at the same
            # depth without either knowing about the other.
            HybridizationBackend(),
            ParticleBackend(),
            ReactionNetworkBackend(),
            ContinuumTransportBackend(),
            PhotophysicsBackend(),
            ReducedModelBackend(),
            ComputationalMatterBackend(),
            SurrogateBackend(),
        ]
    )


def plan_for(
    system: NanoSystem, question: Question, *, ladder: Ladder | None = None
) -> Plan:
    return (ladder or default_ladder()).plan(system, question)


def capabilities(ladder: Ladder | None = None) -> list[dict[str, Any]]:
    """What is actually wired, in the same spirit as Franklin's adapter registry.

    Nothing here claims physical validation. A wired backend means code runs,
    not that its output has been checked against a real material — that is what
    the reality-correction loop is for, and it reports separately.
    """

    rungs = ladder or default_ladder()
    rows: list[dict[str, Any]] = []
    for backend in sorted(rungs.backends(), key=lambda b: int(b.level)):
        available, why = backend.availability()
        rows.append(
            {
                "level": int(backend.level),
                "level_label": backend.level.label,
                "backend": backend.name,
                "status": "wired" if available else "missing",
                "unavailable_reason": "" if available else why,
                "produces": sorted(backend.produces()),
                "requires": sorted(backend.requires()),
                "physical_validation": False,
            }
        )
    return rows
