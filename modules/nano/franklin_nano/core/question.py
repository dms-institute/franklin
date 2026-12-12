"""What is being asked, precisely enough to choose a physics for it.

The selector cannot pick a level from "simulate this material". It can pick one
from "I need the memory capacity to 10% at a cost under a minute". A Question
is that second form: an observable, a tolerance, and a budget. The tolerance is
the load-bearing field — it is what makes a cheap answer *adequate* rather than
merely cheap, and what makes an expensive one *overkill* rather than better.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Question:
    """A request for one observable at a stated tolerance and budget."""

    observable: str
    #: Acceptable relative uncertainty, e.g. 0.10 for "within 10%".
    tolerance: float = 0.10
    #: Wall-clock the answer is worth. The planner will not exceed it silently.
    budget_seconds: float = 60.0
    #: Why this is being asked. Carried into the artifact for later reading.
    purpose: str = ""
    context: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.observable:
            raise ValueError("a question must name an observable")
        if not (0.0 < self.tolerance <= 1.0):
            raise ValueError(
                "tolerance is a relative uncertainty in (0, 1]; "
                f"got {self.tolerance!r}"
            )
        if self.budget_seconds <= 0.0:
            raise ValueError("budget_seconds must be positive")

    def overkill_decades(self, achieved_sigma: float) -> float:
        """How many decades more precise than asked an answer would be.

        Zero when the answer lands at or above the tolerance. This is the term
        the planner charges for: computing a band structure to settle a
        question that a 10% particle estimate would have closed is not free
        rigour, it is a day of cluster time spent on a decision that had
        already been made.
        """

        if achieved_sigma <= 0.0:
            return math.inf
        if achieved_sigma >= self.tolerance:
            return 0.0
        return math.log10(self.tolerance / achieved_sigma)
