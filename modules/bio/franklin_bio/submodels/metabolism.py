"""Flux-balance metabolism: the submodel that actually predicts something.

Solves ``max c.v`` subject to ``S v = 0`` and ``lb <= v <= ub`` — the steady-state
assumption that intracellular metabolite pools neither accumulate nor drain.
That assumption is what makes the problem a linear program instead of a system
of unknown kinetics, and it is why flux balance is predictive at all: it needs
stoichiometry and bounds, both knowable, rather than thousands of rate
constants, mostly not.

Solved with ``scipy.optimize.linprog`` rather than COBRApy, so the module has
one fewer dependency and the formulation is visible. For production use against
a large genome-scale model, wiring COBRApy would be sensible; the pack format is
already its native one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import linprog

from ..core.provenance import EvidenceAudit
from ..data.pack import DataPack

#: Growth below this is treated as no growth. Flux balance returns tiny
#: non-zero objectives from numerical slack, and calling 1e-12 "alive" would
#: make every knockout look survivable.
GROWTH_EPSILON = 1e-6


@dataclass(slots=True)
class FluxSolution:
    """One solved steady state."""

    objective_value: float
    fluxes: dict[str, float] = field(default_factory=dict)
    status: str = "optimal"
    feasible: bool = True
    audit: EvidenceAudit | None = None

    def growing(self) -> bool:
        return self.feasible and self.objective_value > GROWTH_EPSILON

    def active_reactions(self, threshold: float = 1e-9) -> list[str]:
        return sorted(
            key for key, value in self.fluxes.items() if abs(value) > threshold
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "objective_value": round(self.objective_value, 8),
            "status": self.status,
            "feasible": self.feasible,
            "growing": self.growing(),
            "n_active_reactions": len(self.active_reactions()),
            "audit": self.audit.as_dict() if self.audit else None,
        }


def _stoichiometry(pack: DataPack) -> tuple[np.ndarray, list[str], list[str]]:
    metabolites = pack.metabolite_ids()
    reactions = [item.id for item in pack.reactions]
    index = {name: position for position, name in enumerate(metabolites)}
    matrix = np.zeros((len(metabolites), len(reactions)), dtype=float)
    for column, reaction in enumerate(pack.reactions):
        for metabolite, coefficient in reaction.metabolites.items():
            matrix[index[metabolite], column] = coefficient
    return matrix, metabolites, reactions


class MetabolismSubmodel:
    """Steady-state flux distribution over the pack's reaction network."""

    name = "metabolism:flux-balance"
    formalism = "linear_program"
    #: Cell-scale network; alias ``network`` still normalises via ``ScaleLayer``.
    level = "cell"

    def provides(self) -> frozenset[str]:
        return frozenset({"growth_rate", "flux_distribution"})

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def solve(
        self,
        pack: DataPack,
        *,
        knockouts: set[str] | None = None,
        bound_overrides: dict[str, tuple[float, float]] | None = None,
        allocation: Any | None = None,
        audit: bool = True,
    ) -> FluxSolution:
        """Maximise the objective, optionally with genes knocked out.

        ``allocation`` adds an enzyme-capacity constraint. Without it the solver
        assumes enzyme is free, which is why an unconstrained solution can report
        a growth rate no cell has ever reached.
        """

        issues = pack.validate()
        if issues:
            raise ValueError("; ".join(issues[:5]))

        matrix, _, reaction_ids = _stoichiometry(pack)
        lower = np.array([item.lower_bound for item in pack.reactions])
        upper = np.array([item.upper_bound for item in pack.reactions])

        disabled: list[str] = []
        if knockouts:
            for position, reaction in enumerate(pack.reactions):
                if reaction.gene_reaction_rule and not gene_rule_satisfied(
                    reaction.gene_reaction_rule, knockouts
                ):
                    lower[position] = 0.0
                    upper[position] = 0.0
                    disabled.append(reaction.id)

        for reaction_id, (low, high) in (bound_overrides or {}).items():
            position = reaction_ids.index(reaction_id)
            lower[position], upper[position] = low, high

        n = len(reaction_ids)
        objective = np.zeros(n)
        objective[reaction_ids.index(pack.objective)] = -1.0  # linprog minimises

        a_ub = None
        b_ub = None
        if allocation is not None:
            # Absolute value is not linear, so each charged reaction gets an
            # auxiliary variable z >= |v| via z - v >= 0 and z + v >= 0. Assuming
            # irreversibility instead would let a reversible reaction run
            # backwards for free, which is precisely the loophole a capacity
            # constraint exists to close.
            charged = [
                index
                for index, item in enumerate(pack.reactions)
                if allocation.charges(item.subsystem)
            ]
            aux = len(charged)
            objective = np.concatenate([objective, np.zeros(aux)])
            matrix = np.hstack([matrix, np.zeros((matrix.shape[0], aux))])
            lower = np.concatenate([lower, np.zeros(aux)])
            upper = np.concatenate([upper, np.full(aux, np.inf)])

            rows = []
            for slot, index in enumerate(charged):
                # -z - v <= 0  and  -z + v <= 0
                for sign in (1.0, -1.0):
                    row = np.zeros(n + aux)
                    row[index] = sign
                    row[n + slot] = -1.0
                    rows.append(row)
            capacity = np.zeros(n + aux)
            cost = allocation.cost_per_flux()
            for slot in range(aux):
                capacity[n + slot] = cost
            rows.append(capacity)
            a_ub = np.vstack(rows)
            b_ub = np.concatenate(
                [np.zeros(2 * aux), [allocation.budget_g_per_gdw]]
            )

        result = linprog(
            c=objective,
            A_eq=matrix,
            b_eq=np.zeros(matrix.shape[0]),
            A_ub=a_ub,
            b_ub=b_ub,
            bounds=list(zip(lower, upper)),
            method="highs",
        )

        if not result.success:
            return FluxSolution(
                objective_value=0.0,
                fluxes={},
                status=result.message.split(".")[0].lower(),
                feasible=False,
                audit=EvidenceAudit(result="growth_rate") if audit else None,
            )

        fluxes = dict(zip(reaction_ids, (float(v) for v in result.x[:len(reaction_ids)])))
        value = -float(result.fun)

        evidence = None
        if audit:
            # Only the reactions carrying flux contribute to this prediction, so
            # only their bounds are audited. Auditing the whole model would
            # report the weakest parameter anywhere in the network rather than
            # the weakest one this answer actually depends on.
            carrying = [key for key, flux in fluxes.items() if abs(flux) > 1e-9]
            parameters = pack.parameters_for(carrying)
            if allocation is not None:
                # The capacity constraint's parameters shape this answer as
                # much as any bound does, and one of them is FITTED — which
                # makes the whole prediction non-independent. That has to
                # travel with the result.
                parameters = parameters + allocation.parameters()
            evidence = EvidenceAudit(result="growth_rate", parameters=parameters)

        return FluxSolution(
            objective_value=value,
            fluxes=fluxes,
            status="optimal",
            feasible=True,
            audit=evidence,
        )


def gene_rule_satisfied(rule: str, knockouts: set[str]) -> bool:
    """Whether a gene-reaction rule still holds with genes removed.

    Rules are boolean expressions over gene ids using ``and`` and ``or`` with
    parentheses — isozymes are ``or``, complexes are ``and``. Evaluated by
    substituting presence for each identifier and using Python's own parser,
    which handles precedence and nesting correctly rather than approximately.

    The identifier check is not decoration: the rule string comes from a data
    file, and evaluating an arbitrary expression from a data file is how a
    model becomes an execution vector. Anything that is not a plain gene
    identifier or a boolean operator is refused.
    """

    if not rule.strip():
        return True

    tokens = rule.replace("(", " ( ").replace(")", " ) ").split()
    rendered: list[str] = []
    for token in tokens:
        if token in {"and", "or", "(", ")"}:
            rendered.append(token)
        elif token.replace("_", "").replace(".", "").replace("-", "").isalnum():
            rendered.append("False" if token in knockouts else "True")
        else:
            raise ValueError(
                f"gene-reaction rule contains an unexpected token {token!r}; "
                "rules may only contain gene identifiers, 'and', 'or' and "
                "parentheses"
            )

    expression = " ".join(rendered)
    # Only literals and boolean operators remain, and the namespace is empty.
    return bool(eval(expression, {"__builtins__": {}}, {}))  # noqa: S307
