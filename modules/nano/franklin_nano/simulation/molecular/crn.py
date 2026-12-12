"""Level 2 for molecular systems: chemical reaction network kinetics.

The particle level for a DNA-based design is not a spatial simulation. Strand
displacement circuits are well-mixed and dilute; what matters is *which species
are present in what numbers over time*, and space enters only through the
diffusion-limited ceiling on bimolecular rates.

That is worth stating because it is a genuine test of the ladder's design. A
rung is a supplier of observables, not a spatial solver, so a stochastic
reaction network sits at Level 2 alongside Brownian colloid dynamics without
either needing to know about the other. The planner cares that this backend
produces ``species_trajectory`` and costs what it costs.

Uses Gillespie's direct method: exact for the chemical master equation, and the
right choice here because circuits often run at copy numbers where the
deterministic rate equations are simply wrong — a few hundred molecules in a
femtolitre compartment is a regime where fluctuation *is* the behaviour.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: Diffusion-limited bimolecular rate ceiling in water, 1/(M.s). No designed
#: reaction beats this, and a model that reports one has an error in it.
DIFFUSION_LIMIT_M1S1 = 1.0e9

#: Avogadro constant, 1/mol.
N_A = 6.02214076e23


@dataclass(slots=True)
class Reaction:
    """One elementary step."""

    name: str
    reactants: dict[str, int]
    products: dict[str, int]
    #: 1/s for unimolecular, 1/(M.s) for bimolecular.
    rate_constant: float

    def order(self) -> int:
        return sum(self.reactants.values())

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "reactants": dict(self.reactants),
            "products": dict(self.products),
            "rate_constant": self.rate_constant,
            "order": self.order(),
        }


def toehold_rate_constant(toehold_nt: int) -> float:
    """Rate constant for toehold-mediated strand displacement.

    Rises roughly a decade per nucleotide of toehold and plateaus around six to
    seven bases at the diffusion-limited hybridisation rate. This is the single
    most useful design relation in strand-displacement circuits: it means the
    *speed* of a reaction is a sequence choice, tunable over six orders of
    magnitude without changing anything else about the circuit.
    """

    if toehold_nt < 0:
        raise ValueError("toehold length cannot be negative")
    return float(min(6.0e6, 10.0 ** max(toehold_nt, 0)))


@dataclass(slots=True)
class ReactionNetwork:
    """Species, reactions, and the compartment they occupy."""

    species: dict[str, int]           # molecule counts
    reactions: list[Reaction]
    volume_l: float = 1.0e-15         # a femtolitre, roughly a small droplet

    def concentration_m(self, name: str) -> float:
        return self.species.get(name, 0) / (N_A * self.volume_l)

    def validate(self) -> list[str]:
        """Problems worth refusing to simulate."""

        issues: list[str] = []
        known = set(self.species)
        for reaction in self.reactions:
            for name in list(reaction.reactants) + list(reaction.products):
                if name not in known:
                    issues.append(
                        f"reaction {reaction.name!r} references unknown species {name!r}"
                    )
            if reaction.order() == 2 and reaction.rate_constant > DIFFUSION_LIMIT_M1S1:
                issues.append(
                    f"reaction {reaction.name!r} has k={reaction.rate_constant:.2e} "
                    f"1/(M.s), above the {DIFFUSION_LIMIT_M1S1:.0e} diffusion limit"
                )
            if reaction.order() > 2:
                issues.append(
                    f"reaction {reaction.name!r} is order {reaction.order()}; "
                    "termolecular steps in solution are not elementary, so this "
                    "should be decomposed"
                )
        return issues

    def _propensity(self, reaction: Reaction) -> float:
        """Stochastic propensity for one reaction at the current counts."""

        combinations = 1.0
        for name, stoichiometry in reaction.reactants.items():
            count = self.species.get(name, 0)
            if count < stoichiometry:
                return 0.0
            # Falling factorial: the number of distinct reactant sets.
            for offset in range(stoichiometry):
                combinations *= count - offset
            combinations /= math.factorial(stoichiometry)

        order = reaction.order()
        if order == 0:
            return reaction.rate_constant * N_A * self.volume_l
        if order == 1:
            return reaction.rate_constant * combinations
        # Bimolecular: convert from concentration units to counts.
        return reaction.rate_constant * combinations / (N_A * self.volume_l)


@dataclass(slots=True)
class CrnResult:
    times_s: np.ndarray
    counts: np.ndarray                 # (n_samples, n_species)
    species_order: list[str] = field(default_factory=list)
    steps: int = 0
    completed: bool = True

    def series(self, name: str) -> np.ndarray:
        return self.counts[:, self.species_order.index(name)]

    def as_dict(self) -> dict[str, Any]:
        return {
            "n_samples": int(len(self.times_s)),
            "duration_s": float(self.times_s[-1]) if len(self.times_s) else 0.0,
            "steps": self.steps,
            "completed": self.completed,
            "species": list(self.species_order),
            "final_counts": {
                name: int(self.counts[-1, index])
                for index, name in enumerate(self.species_order)
            },
        }


def simulate(
    network: ReactionNetwork,
    *,
    duration_s: float,
    samples: int = 200,
    max_steps: int = 2_000_000,
    seed: int = 0,
) -> CrnResult:
    """Gillespie direct method, sampled onto a regular time grid.

    Returns ``completed=False`` if the step budget ran out before the requested
    duration, rather than silently returning a truncated trajectory that looks
    like a system which stopped reacting.
    """

    issues = network.validate()
    if issues:
        raise ValueError("; ".join(issues))

    rng = np.random.default_rng(seed)
    order = sorted(network.species)
    counts = {name: int(value) for name, value in network.species.items()}
    working = ReactionNetwork(counts, network.reactions, network.volume_l)

    grid = np.linspace(0.0, duration_s, samples)
    recorded = np.zeros((samples, len(order)), dtype=float)
    cursor = 0
    time = 0.0
    steps = 0
    completed = True

    while time < duration_s:
        propensities = np.array(
            [working._propensity(reaction) for reaction in network.reactions]
        )
        total = float(propensities.sum())
        if total <= 0.0:
            # Nothing can react; the state is final for the rest of the window.
            break
        time += float(rng.exponential(1.0 / total))
        while cursor < samples and grid[cursor] <= time:
            recorded[cursor] = [counts.get(name, 0) for name in order]
            cursor += 1
        if time >= duration_s:
            break
        chosen = int(rng.choice(len(network.reactions), p=propensities / total))
        reaction = network.reactions[chosen]
        for name, stoichiometry in reaction.reactants.items():
            counts[name] = counts.get(name, 0) - stoichiometry
        for name, stoichiometry in reaction.products.items():
            counts[name] = counts.get(name, 0) + stoichiometry
        steps += 1
        if steps >= max_steps:
            completed = False
            break

    while cursor < samples:
        recorded[cursor] = [counts.get(name, 0) for name in order]
        cursor += 1

    return CrnResult(
        times_s=grid,
        counts=recorded,
        species_order=order,
        steps=steps,
        completed=completed,
    )


def strand_displacement_circuit(
    *,
    toehold_nt: int = 6,
    gate_copies: int = 200,
    input_copies: int = 50,
    reporter_copies: int = 200,
    volume_l: float = 1.0e-15,
) -> ReactionNetwork:
    """A two-stage displacement cascade: input releases a signal, which fires a
    reporter. The canonical unit a larger circuit is built from."""

    k = toehold_rate_constant(toehold_nt)
    return ReactionNetwork(
        species={
            "input": input_copies,
            "gate": gate_copies,
            "signal": 0,
            "waste": 0,
            "reporter": reporter_copies,
            "fluorescence": 0,
        },
        reactions=[
            Reaction(
                name="input_displaces_gate",
                reactants={"input": 1, "gate": 1},
                products={"signal": 1, "waste": 1},
                rate_constant=k,
            ),
            Reaction(
                name="signal_fires_reporter",
                reactants={"signal": 1, "reporter": 1},
                products={"fluorescence": 1},
                rate_constant=k,
            ),
            Reaction(
                name="gate_leak",
                reactants={"gate": 1},
                products={"signal": 1},
                # Leak: spurious firing without input. The dominant failure mode
                # of real circuits, and the reason a cascade cannot be made
                # arbitrarily deep.
                rate_constant=1.0e-6,
            ),
        ],
        volume_l=volume_l,
    )
