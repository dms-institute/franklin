"""Where a biological parameter came from — including which organism.

This is the module's central claim, so it is worth stating plainly. A whole-cell
model needs thousands of kinetic constants, stoichiometries and bounds. In
practice most are not measurements of the organism being modelled: they are
measured in a relative, inferred from sequence homology, fitted to make the
model behave, or simply assumed. Published models record this — in supplementary
tables, disconnected from the numbers.

The consequence is that a model's prediction and its evidence are separated at
exactly the moment they matter. "Gene X is essential" reads identically whether
it rests on measurements in this organism or on three constants borrowed from a
different genus, and a reader has no way to tell without an archaeology
expedition.

So evidence lives on the parameter, and any result can be audited for the
weakest evidence it depends on.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from enum import IntEnum
from typing import Any


class Evidence(IntEnum):
    """How a parameter was obtained, ordered strongest to weakest.

    Ordered deliberately: an audit reports the *weakest* tier a prediction
    depends on, and ordering makes that a ``max`` rather than a lookup table.
    """

    MEASURED_IN_ORGANISM = 0
    """Measured in the organism being modelled, in vivo."""

    MEASURED_IN_VITRO = 1
    """Measured on the purified component from this organism."""

    MEASURED_IN_RELATED = 2
    """Measured in another species. Carries ``source_organism``."""

    INFERRED_FROM_HOMOLOGY = 3
    """Assigned by sequence similarity to a characterised protein."""

    FITTED = 4
    """Adjusted so the model reproduces an observation. Not independent
    evidence: a prediction resting on fitted parameters cannot also be
    validated by the observation they were fitted to."""

    ESTIMATED = 5
    """From a scaling argument or order-of-magnitude reasoning."""

    ASSUMED = 6
    """Chosen for the model to run. The honest bottom of the scale."""

    @property
    def label(self) -> str:
        return self.name.lower().replace("_", " ")


#: Tiers that constitute independent evidence about this organism.
DIRECT = frozenset({Evidence.MEASURED_IN_ORGANISM, Evidence.MEASURED_IN_VITRO})

#: Tiers a validation claim may not rest on without saying so.
WEAK = frozenset({Evidence.FITTED, Evidence.ESTIMATED, Evidence.ASSUMED})


@dataclass(frozen=True, slots=True)
class Parameter:
    """A biological constant with its evidence."""

    name: str
    value: float
    unit: str
    evidence: Evidence
    #: Species the value was measured in. Required for MEASURED_IN_RELATED and
    #: INFERRED_FROM_HOMOLOGY, because "borrowed" without saying from where is
    #: not meaningfully better than "assumed".
    source_organism: str = ""
    source: str = ""
    sigma: float | None = None
    conditions: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.unit:
            raise ValueError(f"parameter {self.name!r} has no unit")
        needs_organism = {
            Evidence.MEASURED_IN_RELATED,
            Evidence.INFERRED_FROM_HOMOLOGY,
        }
        if self.evidence in needs_organism and not self.source_organism:
            raise ValueError(
                f"parameter {self.name!r} is {self.evidence.label} but names no "
                "source organism; borrowed evidence must say what it was "
                "borrowed from"
            )
        if self.sigma is not None and self.sigma < 0.0:
            raise ValueError(f"parameter {self.name!r} has negative sigma")

    def relative_sigma(self) -> float:
        """Fractional uncertainty; infinite when never established."""

        if self.sigma is None:
            return math.inf
        if self.value == 0.0:
            return math.inf if self.sigma > 0.0 else 0.0
        return abs(self.sigma / self.value)

    def is_direct(self) -> bool:
        return self.evidence in DIRECT

    def is_weak(self) -> bool:
        return self.evidence in WEAK

    def borrowed_from(self) -> str:
        return self.source_organism if self.source_organism else ""

    def with_evidence(
        self, evidence: Evidence, *, source_organism: str = "", source: str = ""
    ) -> "Parameter":
        return replace(
            self,
            evidence=evidence,
            source_organism=source_organism or self.source_organism,
            source=source or self.source,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "evidence": self.evidence.name,
            "source_organism": self.source_organism,
            "source": self.source,
            "sigma": self.sigma,
            "conditions": dict(self.conditions),
        }


@dataclass(slots=True)
class EvidenceAudit:
    """What evidence a result actually rests on."""

    result: str
    parameters: list[Parameter] = field(default_factory=list)

    def weakest(self) -> Evidence:
        if not self.parameters:
            return Evidence.ASSUMED
        return max(item.evidence for item in self.parameters)

    def by_tier(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.parameters:
            counts[item.evidence.name] = counts.get(item.evidence.name, 0) + 1
        return counts

    def borrowed(self) -> dict[str, list[str]]:
        """Parameters taken from other organisms, grouped by species."""

        out: dict[str, list[str]] = {}
        for item in self.parameters:
            organism = item.borrowed_from()
            if organism:
                out.setdefault(organism, []).append(item.name)
        return out

    def independent(self) -> bool:
        """Whether the result rests on evidence independent of the model.

        False when any input was fitted: a prediction built on parameters tuned
        to reproduce an observation cannot then be validated against that
        observation. This is the check that separates a real test from a
        circular one, and it is easy to lose track of in a model with thousands
        of parameters.
        """

        return not any(item.evidence is Evidence.FITTED for item in self.parameters)

    def qualify(self) -> str:
        """One sentence a reader can act on."""

        if not self.parameters:
            return f"{self.result}: no parameters recorded; evidence unknown"
        weakest = self.weakest()
        borrowed = self.borrowed()
        parts = [f"{self.result} rests on {len(self.parameters)} parameters"]
        parts.append(f"weakest evidence is {weakest.label}")
        if borrowed:
            detail = "; ".join(
                f"{len(names)} from {organism}" for organism, names in borrowed.items()
            )
            parts.append(f"borrowed: {detail}")
        if not self.independent():
            parts.append(
                "NOT independent: some inputs were fitted, so this cannot "
                "validate against the data they were fitted to"
            )
        return "; ".join(parts)

    def as_dict(self) -> dict[str, Any]:
        return {
            "result": self.result,
            "n_parameters": len(self.parameters),
            "weakest_evidence": self.weakest().name,
            "by_tier": self.by_tier(),
            "borrowed": self.borrowed(),
            "independent": self.independent(),
            "qualification": self.qualify(),
        }


def measured(
    name: str, value: float, unit: str, *, source: str, sigma: float | None = None
) -> Parameter:
    return Parameter(
        name, value, unit, Evidence.MEASURED_IN_ORGANISM, source=source, sigma=sigma
    )


def borrowed(
    name: str,
    value: float,
    unit: str,
    *,
    organism: str,
    source: str = "",
    sigma: float | None = None,
) -> Parameter:
    return Parameter(
        name,
        value,
        unit,
        Evidence.MEASURED_IN_RELATED,
        source_organism=organism,
        source=source,
        sigma=sigma,
    )


def estimated(name: str, value: float, unit: str, *, source: str = "") -> Parameter:
    return Parameter(name, value, unit, Evidence.ESTIMATED, source=source)


def assumed(name: str, value: float, unit: str, *, source: str = "") -> Parameter:
    return Parameter(name, value, unit, Evidence.ASSUMED, source=source)
