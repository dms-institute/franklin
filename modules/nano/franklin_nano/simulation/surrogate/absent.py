"""What stands on Level 5 when the learned surrogate is not in this checkout.

``surrogate/model.py`` is not part of the public repository. The ladder keeps
the rung and reports it unavailable, the same as an engine that is not
installed, and anything that truly needs a surrogate refuses by name.
"""

from __future__ import annotations

from typing import Any

from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level

REASON = (
    "the learned surrogate (franklin_nano.simulation.surrogate.model) is not "
    "included in this copy of Franklin"
)


def is_missing(exc: ModuleNotFoundError) -> bool:
    """True only for the surrogate itself, not for something it imports."""

    return exc.name == f"{__package__}.model"


class AbsentSurrogate:
    """Level 5, declared and unavailable."""

    level = Level.SURROGATE
    name = "surrogate:not-included"

    def produces(self) -> frozenset[str]:
        return frozenset()

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        return False, REASON

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        return float("inf")

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        return float("inf")

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        raise RuntimeError(f"{self.name} cannot run: {REASON}")
