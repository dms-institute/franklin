"""One compatibility check's answer: what was measured against what limit."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Finding:
    """``measured`` against ``required``, with the reasoning in ``detail``."""

    check: str
    passed: bool
    detail: str
    measured: float
    required: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)
