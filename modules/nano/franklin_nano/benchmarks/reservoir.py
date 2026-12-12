"""Reservoir-computing benchmarks: can the medium do a named task?

The battery in ``computational_matter.metrics`` says what properties a medium
has. This says whether those properties add up to a task being solved, which is
a different and stricter question — a medium can post a respectable memory
capacity and still fail NARMA because the memory and the nonlinearity are not
available at the same time.

Every benchmark trains a linear readout on the first part of the record and
scores on the rest. The readout is linear on purpose: if a nonlinear readout
were allowed, it could supply the computation itself and the benchmark would
measure the readout rather than the material.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from ..computational_matter.metrics import _design, _ridge_r2, WASHOUT


def narma(order: int, drive: np.ndarray) -> np.ndarray:
    """NARMA-``order`` target sequence driven by ``drive`` scaled to [0, 0.5]."""

    drive = np.asarray(drive, dtype=float)
    span = drive.max() - drive.min()
    u = 0.5 * (drive - drive.min()) / (span if span > 0 else 1.0)
    y = np.zeros(len(u))
    for t in range(order, len(u)):
        y[t] = (
            0.3 * y[t - 1]
            + 0.05 * y[t - 1] * np.sum(y[t - order : t])
            + 1.5 * u[t - order] * u[t - 1]
            + 0.1
        )
    return y


def parity(drive: np.ndarray, delay: int) -> np.ndarray:
    """Delayed parity of the binarised input — a purely nonlinear memory task."""

    bits = (np.asarray(drive, dtype=float) > np.median(drive)).astype(int)
    out = np.zeros(len(bits))
    for t in range(delay + 2, len(bits)):
        out[t] = bits[t - delay] ^ bits[t - delay - 1] ^ bits[t - delay - 2]
    return out


def score_task(
    channels: np.ndarray, target: np.ndarray, *, skip: int = WASHOUT
) -> float:
    """Held-out r-squared for a linear readout onto ``target``."""

    channels = np.asarray(channels, dtype=float)[skip:]
    target = np.asarray(target, dtype=float)[skip:]
    n = min(len(channels), len(target))
    if n < 32:
        return 0.0
    return _ridge_r2(_design(channels[:n]), target[:n])


@dataclass(slots=True)
class BenchmarkResult:
    narma10_r2: float
    narma5_r2: float
    parity3_r2: float
    best_task: str
    n_samples: int

    def solves_anything(self) -> tuple[bool, str]:
        best = max(self.narma10_r2, self.narma5_r2, self.parity3_r2)
        if best < 0.1:
            return False, (
                f"no task exceeded r2 0.10 (best {best:.3f} on {self.best_task}); "
                "the medium's properties do not combine into a solved task"
            )
        return True, f"{self.best_task} at r2 {best:.3f}"

    def as_dict(self) -> dict[str, Any]:
        ok, reason = self.solves_anything()
        return {
            "narma10_r2": round(self.narma10_r2, 4),
            "narma5_r2": round(self.narma5_r2, 4),
            "parity3_r2": round(self.parity3_r2, 4),
            "best_task": self.best_task,
            "n_samples": self.n_samples,
            "solves_a_task": ok,
            "verdict": reason,
        }


def run(drive: np.ndarray, channels: np.ndarray) -> BenchmarkResult:
    scores = {
        "narma10": score_task(channels, narma(10, drive)),
        "narma5": score_task(channels, narma(5, drive)),
        "parity3": score_task(channels, parity(drive, 3)),
    }
    best = max(scores, key=scores.get)
    return BenchmarkResult(
        narma10_r2=scores["narma10"],
        narma5_r2=scores["narma5"],
        parity3_r2=scores["parity3"],
        best_task=best,
        n_samples=len(channels),
    )
