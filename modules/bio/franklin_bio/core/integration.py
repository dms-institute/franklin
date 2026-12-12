"""Reconciling submodels: the integration contract, solved rather than iterated.

Metabolism and expression are coupled in both directions. Growth rate sets the
dilution that sets steady-state protein levels; protein levels set the ATP cost
of maintaining the proteome; that cost is a demand on the flux problem, which
sets growth rate. It is a fixed point, not a pipeline.

Treating it as a pipeline — run metabolism, then expression, done — gives an
answer that depends on which submodel ran first, and quietly reports a growth
rate the cell could not sustain because nothing charged it for its own
proteome. So this solves for consistency and *reports whether it converged*,
because a coupling that oscillates is a real result about the model rather than
something to average away.

The damping is not decoration. Undamped, the loop can overshoot: a high growth
estimate implies a large proteome, a large proteome implies a heavy ATP bill,
the bill drives growth low, low growth implies a small proteome, and the
iteration rings between the two instead of settling.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..data.pack import DataPack
from ..submodels.expression import ExpressionState, ExpressionSubmodel
from ..submodels.metabolism import FluxSolution, MetabolismSubmodel
from .provenance import EvidenceAudit


@dataclass(slots=True)
class IntegratedState:
    """One consistent solution across submodels."""

    growth_rate_per_h: float
    flux: FluxSolution
    expression: ExpressionState
    iterations: int
    converged: bool
    residual: float
    history: list[float] = field(default_factory=list)
    audit: EvidenceAudit | None = None
    #: Growth the metabolic model would report with no proteome to pay for.
    unburdened_growth_per_h: float = 0.0

    def burden_cost(self) -> float:
        """Fraction of growth given up to maintaining the proteome."""

        if self.unburdened_growth_per_h <= 0.0:
            return 0.0
        return 1.0 - self.growth_rate_per_h / self.unburdened_growth_per_h

    def as_dict(self) -> dict[str, Any]:
        return {
            "growth_rate_per_h": round(self.growth_rate_per_h, 6),
            "unburdened_growth_per_h": round(self.unburdened_growth_per_h, 6),
            "burden_cost_fraction": round(self.burden_cost(), 4),
            "atp_demand_mmol_gdw_h": round(
                self.expression.atp_demand_mmol_gdw_h, 4
            ),
            "iterations": self.iterations,
            "converged": self.converged,
            "residual": float(f"{self.residual:.3e}"),
            "history": [round(v, 6) for v in self.history],
            "expression": self.expression.as_dict(),
            "audit": self.audit.as_dict() if self.audit else None,
        }


def solve_coupled(
    pack: DataPack,
    *,
    metabolism: MetabolismSubmodel | None = None,
    expression: ExpressionSubmodel | None = None,
    maintenance_reaction: str = "ATPM",
    tolerance: float = 1e-4,
    max_iterations: int = 50,
    damping: float = 0.5,
) -> IntegratedState:
    """Solve metabolism and expression to mutual consistency.

    ``damping`` blends each new growth estimate with the previous one. At 1.0
    the iteration is undamped and can ring; at 0.5 it settles in a handful of
    steps for the couplings seen here.
    """

    flux_engine = metabolism or MetabolismSubmodel()
    expression_engine = expression or ExpressionSubmodel()

    available, why = expression_engine.availability()
    if not available:
        raise RuntimeError(f"expression submodel unavailable: {why}")

    baseline = flux_engine.solve(pack)
    if not baseline.growing():
        raise RuntimeError(
            "metabolism does not grow before any burden is applied; "
            "the pack is the problem, not the coupling"
        )

    unburdened = baseline.objective_value
    maintenance = pack.reaction(maintenance_reaction)
    base_maintenance = maintenance.lower_bound

    growth = unburdened
    history: list[float] = [growth]
    state = expression_engine.steady_state(growth)
    solution = baseline
    residual = float("inf")
    converged = False
    iteration = 0

    for iteration in range(1, max_iterations + 1):
        state = expression_engine.steady_state(growth)
        demand = base_maintenance + state.atp_demand_mmol_gdw_h

        solution = flux_engine.solve(
            pack,
            bound_overrides={
                maintenance_reaction: (demand, max(demand, maintenance.upper_bound))
            },
        )
        proposed = solution.objective_value if solution.feasible else 0.0

        residual = abs(proposed - growth)
        growth = damping * proposed + (1.0 - damping) * growth
        history.append(growth)

        if residual < tolerance:
            converged = True
            break

    if not converged:
        # Say so. A ringing coupling is a statement about the model — usually
        # that the burden is steep enough to make the fixed point unstable —
        # and averaging the last few iterates would hide exactly that.
        state.converged = False

    audit = EvidenceAudit(
        result="coupled_growth_rate",
        parameters=(
            (solution.audit.parameters if solution.audit else [])
            + expression_engine.audit().parameters
        ),
    )

    return IntegratedState(
        growth_rate_per_h=growth,
        flux=solution,
        expression=state,
        iterations=iteration,
        converged=converged,
        residual=residual,
        history=history,
        audit=audit,
        unburdened_growth_per_h=unburdened,
    )
