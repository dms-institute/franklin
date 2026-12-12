"""Proteome allocation: why a real cell cannot grow as fast as flux balance says.

Flux balance assumes enzyme is free. Given a stoichiometrically feasible route
it will run it at any rate the bounds allow, which is how the reduced pack
reported 4.63 /h — a nine-minute doubling time, roughly twice the fastest growth
ever measured in this organism. Nothing in the stoichiometry could catch it; the
cell geometry made it visible by turning it into a twenty-micrometre rod.

The fix is physiology, not a bound. Every flux needs enzyme, enzyme is protein,
and protein is a finite share of dry mass:

    sum_i  |v_i| / (kcat_i * 3600) * MW_i  <=  proteome budget

Adding that one inequality does three things at once. Growth lands in the range
a cell can actually reach; overflow metabolism appears for the right reason,
because at high uptake the cell prefers a low-enzyme, low-yield route over a
high-enzyme, high-yield one; and the constraint couples directly to the
expression submodel, which was already costing the proteome in ATP without
anything charging it for *mass*.

Absolute value is handled by auxiliary variables rather than by assuming
irreversibility, so reversible reactions are charged for enzyme whichever
direction they run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..core.provenance import Evidence, EvidenceAudit, Parameter

#: Seconds per hour, for turning a per-second turnover into a per-hour one.
SECONDS_PER_HOUR = 3600.0


@dataclass(slots=True)
class ProteomeAllocation:
    """The enzyme-capacity constraint and its parameters."""

    #: Turnover number applied to every catalysed reaction, 1/s.
    kcat_per_s: float = 13.7
    #: Average enzyme mass, g/mmol (i.e. kDa).
    enzyme_mw_g_per_mmol: float = 40.0
    #: Enzyme mass available per gram dry weight.
    budget_g_per_gdw: float = 0.24
    #: Reactions exempt from the charge — exchanges and demands are not enzymes.
    exempt_subsystems: frozenset[str] = frozenset({"exchange", "biomass"})

    def cost_per_flux(self) -> float:
        """Grams of enzyme per unit flux, the coefficient in the constraint."""

        return self.enzyme_mw_g_per_mmol / (self.kcat_per_s * SECONDS_PER_HOUR)

    def charges(self, subsystem: str) -> bool:
        return subsystem not in self.exempt_subsystems

    def parameters(self) -> list[Parameter]:
        return [
            Parameter(
                "kcat_per_s", self.kcat_per_s, "1/s", Evidence.MEASURED_IN_RELATED,
                source_organism="Escherichia coli",
                source="median enzyme turnover across the metabolic network",
                sigma=10.0,
            ),
            Parameter(
                "enzyme_mw_g_per_mmol", self.enzyme_mw_g_per_mmol, "g/mmol",
                Evidence.MEASURED_IN_RELATED, source_organism="Escherichia coli",
                source="median metabolic enzyme mass", sigma=12.0,
            ),
            Parameter(
                # FITTED, and the tier matters. This number was chosen so the
                # model reproduces the known maximum growth rate, which means a
                # growth prediction from it cannot also be *evidence about*
                # growth. EvidenceAudit.independent() returns False whenever
                # this parameter is in play, which is the correct and easily
                # forgotten consequence.
                "proteome_budget_g_per_gdw", self.budget_g_per_gdw, "g/gDW",
                Evidence.FITTED,
                source=(
                    "calibrated so unconstrained aerobic growth matches the "
                    "measured maximum near 2 /h; not independent evidence"
                ),
                sigma=0.05,
            ),
        ]

    def audit(self) -> EvidenceAudit:
        return EvidenceAudit(result="proteome_allocation", parameters=self.parameters())

    def as_dict(self) -> dict[str, Any]:
        return {
            "kcat_per_s": self.kcat_per_s,
            "enzyme_mw_g_per_mmol": self.enzyme_mw_g_per_mmol,
            "budget_g_per_gdw": self.budget_g_per_gdw,
            "cost_per_flux": self.cost_per_flux(),
            "exempt_subsystems": sorted(self.exempt_subsystems),
            "audit": self.audit().as_dict(),
        }


@dataclass(slots=True)
class AllocationResult:
    """How much of the enzyme budget a solution actually spent."""

    used_g_per_gdw: float
    budget_g_per_gdw: float
    binding: bool
    by_subsystem: dict[str, float] = field(default_factory=dict)

    def utilisation(self) -> float:
        if self.budget_g_per_gdw <= 0.0:
            return 0.0
        return self.used_g_per_gdw / self.budget_g_per_gdw

    def as_dict(self) -> dict[str, Any]:
        return {
            "used_g_per_gdw": round(self.used_g_per_gdw, 5),
            "budget_g_per_gdw": self.budget_g_per_gdw,
            "utilisation": round(self.utilisation(), 4),
            "binding": self.binding,
            "by_subsystem": {
                key: round(value, 5)
                for key, value in sorted(
                    self.by_subsystem.items(), key=lambda kv: -kv[1]
                )
            },
        }


def evaluate(
    allocation: ProteomeAllocation,
    fluxes: dict[str, float],
    subsystems: dict[str, str],
) -> AllocationResult:
    """Enzyme mass a flux distribution implies, split by subsystem."""

    cost = allocation.cost_per_flux()
    total = 0.0
    by_subsystem: dict[str, float] = {}
    for reaction_id, flux in fluxes.items():
        subsystem = subsystems.get(reaction_id, "")
        if not allocation.charges(subsystem):
            continue
        spend = abs(flux) * cost
        total += spend
        if spend > 0.0:
            by_subsystem[subsystem] = by_subsystem.get(subsystem, 0.0) + spend
    return AllocationResult(
        used_g_per_gdw=total,
        budget_g_per_gdw=allocation.budget_g_per_gdw,
        binding=total >= allocation.budget_g_per_gdw * 0.999,
        by_subsystem=by_subsystem,
    )
