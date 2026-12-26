"""Measuring influence between two coupled dynamical systems.

Section 13's measurement content. Every quantity here is computed from two time
series and knows nothing about what produced them, which is the point: the same
estimators apply to a substrate driven by a simulated neural population, to two
regions of one substrate, or — with approvals and an instrument this module
does not provide — to a biological recording.

Directionality is the hard part and the reason there are three estimators
rather than one. Correlation cannot tell influence from common drive; Granger
causality can, but only for linear predictable structure; transfer entropy
catches nonlinear coupling but needs far more data and is biased at small
sample counts. They disagree in informative ways, so all three are reported and
:func:`coupling_report` says when they disagree rather than averaging them.

Each estimator is validated in the tests against systems with *known* coupling,
including the null case, because an estimator that reports influence between
two independent noise series is worse than no estimator.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np


def _standardise(series: np.ndarray) -> np.ndarray:
    series = np.asarray(series, dtype=float).ravel()
    spread = series.std()
    return (series - series.mean()) / (spread if spread > 0 else 1.0)


def granger_causality(
    source: np.ndarray, target: np.ndarray, *, order: int = 5
) -> float:
    """Log-ratio of prediction error for ``target`` with and without ``source``.

    Zero means the source adds nothing beyond the target's own past. Positive
    means it helps. This is the linear estimator: it will miss a purely
    nonlinear coupling entirely, which is why transfer entropy sits beside it.
    """

    source = _standardise(source)
    target = _standardise(target)
    n = min(len(source), len(target))
    if n < 8 * order:
        return 0.0

    rows = n - order
    own = np.column_stack(
        [target[order - lag - 1 : order - lag - 1 + rows] for lag in range(order)]
        + [np.ones(rows)]
    )
    joint = np.column_stack(
        [own]
        + [source[order - lag - 1 : order - lag - 1 + rows] for lag in range(order)]
    )
    y = target[order : order + rows]

    def residual_variance(design: np.ndarray) -> float:
        coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
        residual = y - design @ coefficients
        return float(np.mean(residual**2))

    restricted = residual_variance(own)
    unrestricted = residual_variance(joint)
    if unrestricted <= 0.0 or restricted <= 0.0:
        return 0.0
    return max(0.0, math.log(restricted / unrestricted))


def transfer_entropy(
    source: np.ndarray, target: np.ndarray, *, bins: int = 6, lag: int = 1
) -> float:
    """Information the source's past adds about the target's next value.

    Binned estimator over ``T(S->X) = H(X_t | X_{t-1}) - H(X_t | X_{t-1}, S_{t-lag})``
    in nats. Nonlinear couplings show up here that Granger misses, at the cost
    of needing more samples; below a few hundred the bias is comparable to the
    signal and the value should not be trusted on its own.
    """

    source = _standardise(source)
    target = _standardise(target)
    n = min(len(source), len(target))
    if n < 64:
        return 0.0

    def digitise(series: np.ndarray) -> np.ndarray:
        edges = np.quantile(series, np.linspace(0, 1, bins + 1)[1:-1])
        return np.digitize(series, edges)

    x = digitise(target)
    s = digitise(source)
    future = x[lag + 1 :]
    past = x[lag : -1]
    driver = s[: -lag - 1]
    size = min(len(future), len(past), len(driver))
    future, past, driver = future[:size], past[:size], driver[:size]

    joint = np.zeros((bins, bins, bins))
    for f, p, d in zip(future, past, driver):
        joint[f, p, d] += 1.0
    joint /= joint.sum()

    fp = joint.sum(axis=2)
    pd = joint.sum(axis=0)
    p_only = joint.sum(axis=(0, 2))

    total = 0.0
    for f in range(bins):
        for p in range(bins):
            for d in range(bins):
                value = joint[f, p, d]
                if value <= 0:
                    continue
                numerator = value * p_only[p]
                denominator = fp[f, p] * pd[p, d]
                if numerator <= 0 or denominator <= 0:
                    continue
                total += value * math.log(numerator / denominator)
    return max(0.0, total)


def phase_locking_value(a: np.ndarray, b: np.ndarray) -> float:
    """Consistency of the phase difference between two signals, in [0, 1].

    Uses an FFT-based analytic signal. 1 means the phase difference is
    constant — locked — and 0 means it wanders uniformly. Unlike the causal
    measures this is symmetric: it says the two are synchronised, not which
    leads.
    """

    def analytic(series: np.ndarray) -> np.ndarray:
        series = _standardise(series)
        n = len(series)
        spectrum = np.fft.fft(series)
        weights = np.zeros(n)
        weights[0] = 1.0
        if n % 2 == 0:
            weights[n // 2] = 1.0
            weights[1 : n // 2] = 2.0
        else:
            weights[1 : (n + 1) // 2] = 2.0
        return np.fft.ifft(spectrum * weights)

    n = min(len(a), len(b))
    if n < 16:
        return 0.0
    phase_a = np.angle(analytic(a[:n]))
    phase_b = np.angle(analytic(b[:n]))
    return float(abs(np.mean(np.exp(1j * (phase_a - phase_b)))))


@dataclass(slots=True)
class CouplingReport:
    """Bidirectional influence between two systems."""

    granger_forward: float
    granger_reverse: float
    transfer_entropy_forward: float
    transfer_entropy_reverse: float
    phase_locking: float
    n_samples: int

    def direction(self) -> str:
        """Which way influence runs, or that the estimators disagree."""

        g_net = self.granger_forward - self.granger_reverse
        t_net = self.transfer_entropy_forward - self.transfer_entropy_reverse
        threshold = 0.02
        if abs(g_net) < threshold and abs(t_net) < threshold:
            return "no detectable coupling"
        if g_net > threshold and t_net > threshold:
            return "forward"
        if g_net < -threshold and t_net < -threshold:
            return "reverse"
        if (g_net > 0) != (t_net > 0):
            return (
                "estimators disagree: Granger says "
                f"{'forward' if g_net > 0 else 'reverse'}, transfer entropy says "
                f"{'forward' if t_net > 0 else 'reverse'}; likely nonlinear "
                "coupling or too few samples"
            )
        return "bidirectional"

    def as_dict(self) -> dict[str, Any]:
        return {
            "granger_forward": round(self.granger_forward, 5),
            "granger_reverse": round(self.granger_reverse, 5),
            "transfer_entropy_forward": round(self.transfer_entropy_forward, 5),
            "transfer_entropy_reverse": round(self.transfer_entropy_reverse, 5),
            "phase_locking": round(self.phase_locking, 5),
            "direction": self.direction(),
            "n_samples": self.n_samples,
        }


def coupling_report(a: np.ndarray, b: np.ndarray) -> CouplingReport:
    """Measure influence in both directions between two signals."""

    a = np.asarray(a, dtype=float).ravel()
    b = np.asarray(b, dtype=float).ravel()
    return CouplingReport(
        granger_forward=granger_causality(a, b),
        granger_reverse=granger_causality(b, a),
        transfer_entropy_forward=transfer_entropy(a, b),
        transfer_entropy_reverse=transfer_entropy(b, a),
        phase_locking=phase_locking_value(a, b),
        n_samples=int(min(len(a), len(b))),
    )
