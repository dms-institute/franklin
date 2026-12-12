"""Where a number came from, carried on the number.

Every property in a NanoSystem is a :class:`Quantity`, and every Quantity says
how it was obtained. This is not bookkeeping for its own sake. The whole module
exists to close a loop between simulation and measurement, and that loop is
meaningless if a simulated conductivity and a measured one are the same type of
thing. A fit that trains on ``simulated`` values and reports agreement with
reality has proved nothing; the identification code refuses it on this field.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any


class Provenance(str, Enum):
    """How a value was obtained, ordered from weakest to strongest claim."""

    #: Chosen by the designer. A target, not a fact about any material.
    SPECIFIED = "specified"
    #: Taken from a published source. Carries that source's conditions with it.
    LITERATURE = "literature"
    #: Produced by one of the simulation levels in this module.
    SIMULATED = "simulated"
    #: Derived by fitting a model to other values. No stronger than its inputs.
    INFERRED = "inferred"
    #: Read off a physical instrument.
    MEASURED = "measured"
    #: Value unknown; the bounds are the content.
    UNCERTAIN = "uncertain"


#: Provenances that describe the world rather than an intention or a model.
#: Reality-correction compares model output against exactly these.
EMPIRICAL = frozenset({Provenance.MEASURED})

#: Provenances a model may legitimately be fitted from.
FITTABLE = frozenset(
    {Provenance.MEASURED, Provenance.SIMULATED, Provenance.LITERATURE}
)


@dataclass(frozen=True, slots=True)
class Quantity:
    """A physical value with units, uncertainty and provenance.

    ``sigma`` is a one-standard-deviation absolute uncertainty in the same unit
    as ``value``. A Quantity with no uncertainty is a claim of infinite
    precision, so anything not explicitly given one is treated as unknown
    rather than exact — see :meth:`relative_sigma`.
    """

    value: float
    unit: str
    provenance: Provenance
    sigma: float | None = None
    source: str = ""
    conditions: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.sigma is not None and self.sigma < 0.0:
            raise ValueError("sigma is a standard deviation and cannot be negative")
        if not self.unit:
            raise ValueError("a quantity without a unit is not a physical value")

    def relative_sigma(self) -> float:
        """Fractional uncertainty, or ``inf`` when it was never established.

        Unknown is deliberately not zero. A planner choosing the cheapest
        adequate level reads this, and a missing uncertainty that read as zero
        would make an unvalidated guess look like the best evidence available.
        """

        if self.sigma is None:
            return math.inf
        if self.value == 0.0:
            return math.inf if self.sigma > 0.0 else 0.0
        return abs(self.sigma / self.value)

    def is_empirical(self) -> bool:
        return self.provenance in EMPIRICAL

    def with_provenance(self, provenance: Provenance, *, source: str = "") -> Quantity:
        return replace(self, provenance=provenance, source=source or self.source)

    def agrees_with(self, other: Quantity, *, sigmas: float = 2.0) -> bool:
        """Whether two values overlap within a combined uncertainty band.

        Used by reality-correction to decide whether a prediction survived.
        Both sides contribute their own uncertainty; a prediction with no
        stated uncertainty cannot agree with anything, which is the correct
        outcome rather than an inconvenience.
        """

        if self.unit != other.unit:
            raise ValueError(
                f"cannot compare {self.unit!r} with {other.unit!r}"
            )
        left = self.sigma
        right = other.sigma
        if left is None or right is None:
            return False
        band = sigmas * math.hypot(left, right)
        return abs(self.value - other.value) <= band

    def as_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "unit": self.unit,
            "provenance": self.provenance.value,
            "sigma": self.sigma,
            "source": self.source,
            "conditions": dict(self.conditions),
        }


def specified(value: float, unit: str, *, source: str = "design") -> Quantity:
    return Quantity(value, unit, Provenance.SPECIFIED, source=source)


def literature(
    value: float, unit: str, *, source: str, sigma: float | None = None
) -> Quantity:
    if not source:
        raise ValueError("a literature value without a citation is not a literature value")
    return Quantity(value, unit, Provenance.LITERATURE, sigma=sigma, source=source)


def simulated(
    value: float, unit: str, *, source: str, sigma: float | None = None
) -> Quantity:
    return Quantity(value, unit, Provenance.SIMULATED, sigma=sigma, source=source)


def measured(
    value: float, unit: str, *, source: str, sigma: float | None = None
) -> Quantity:
    return Quantity(value, unit, Provenance.MEASURED, sigma=sigma, source=source)


def inferred(
    value: float, unit: str, *, source: str, sigma: float | None = None
) -> Quantity:
    return Quantity(value, unit, Provenance.INFERRED, sigma=sigma, source=source)
