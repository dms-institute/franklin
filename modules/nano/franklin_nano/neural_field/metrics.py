"""Evaluating a medium as an artificial neural field.

Section 7. The brief is explicit that the target is *functional dynamics*, not
a literal imitation of neurons, so nothing here looks for spikes or membrane
potentials. It looks for the dynamical properties that make a field compute:
does activity spread, does it come back, does it persist, does the medium hold
more than one timescale, does it settle into distinguishable states.

These are all measurable on the same ``(drive, channels, times)`` record the
reservoir battery consumes, which is the point — a candidate material is
scored for both roles from one experiment rather than two.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

WASHOUT = 40


def propagation_speed(
    channels: np.ndarray, positions_m: np.ndarray, times_s: np.ndarray
) -> tuple[float, float]:
    """Speed and quality of a disturbance travelling across the array.

    Cross-correlates each channel against the first and fits distance against
    lag. Returns ``(speed_m_s, r2)``; the r-squared matters more than the
    speed, because a poor fit means activity is not propagating at all — it is
    appearing everywhere at once, which is a global mode rather than a field.
    """

    channels = np.asarray(channels, dtype=float)[WASHOUT:]
    if len(channels) < 32 or channels.shape[1] < 3:
        return 0.0, 0.0
    dt = float(np.mean(np.diff(np.asarray(times_s, dtype=float)[WASHOUT:])))
    reference = channels[:, 0] - channels[:, 0].mean()
    lags: list[float] = []
    distances: list[float] = []
    for index in range(1, channels.shape[1]):
        signal = channels[:, index] - channels[:, index].mean()
        correlation = np.correlate(signal, reference, mode="full")
        lag = int(np.argmax(correlation)) - (len(reference) - 1)
        lags.append(lag * dt)
        distances.append(
            float(np.linalg.norm(positions_m[index] - positions_m[0]))
        )
    lag_array = np.array(lags)
    distance_array = np.array(distances)
    if np.allclose(lag_array, 0.0):
        return math.inf, 0.0
    slope, intercept = np.polyfit(lag_array, distance_array, 1)
    predicted = slope * lag_array + intercept
    residual = float(np.sum((distance_array - predicted) ** 2))
    total = float(np.sum((distance_array - distance_array.mean()) ** 2))
    r2 = 0.0 if total <= 0 else max(0.0, 1.0 - residual / total)
    return abs(float(slope)), r2


def timescale_spread(channels: np.ndarray, times_s: np.ndarray) -> float:
    """Ratio of slowest to fastest autocorrelation time across channels.

    A field that computes over multiple horizons needs more than one clock. A
    spread near 1 means every channel relaxes at the same rate, so the medium
    has a single timescale however many electrodes are watching it.
    """

    channels = np.asarray(channels, dtype=float)[WASHOUT:]
    times_s = np.asarray(times_s, dtype=float)[WASHOUT:]
    if len(channels) < 32:
        return 1.0
    dt = float(np.mean(np.diff(times_s)))
    taus: list[float] = []
    for index in range(channels.shape[1]):
        signal = channels[:, index] - channels[:, index].mean()
        norm = float(np.sum(signal**2))
        if norm <= 0:
            continue
        correlation = np.correlate(signal, signal, mode="full")[len(signal) - 1 :]
        correlation = correlation / norm
        below = np.nonzero(correlation < 1.0 / math.e)[0]
        taus.append(float(below[0] * dt) if len(below) else float(len(signal) * dt))
    if len(taus) < 2:
        return 1.0
    fastest = max(min(taus), 1e-12)
    return float(max(taus) / fastest)


def persistent_state(channels: np.ndarray, drive: np.ndarray) -> float:
    """Fraction of state variance that outlives the drive going quiet.

    Measured over the samples where the drive sits in its lowest decile: if the
    state still holds structure there, the medium is carrying something of its
    own rather than merely echoing the input.
    """

    channels = np.asarray(channels, dtype=float)[WASHOUT:]
    drive = np.asarray(drive, dtype=float)[WASHOUT:]
    if len(channels) < 32:
        return 0.0
    quiet = drive <= np.quantile(drive, 0.10)
    if quiet.sum() < 8:
        return 0.0
    scale = channels.std(axis=0)
    scale[scale == 0] = 1.0
    quiet_spread = float(np.mean(channels[quiet].std(axis=0) / scale))
    return float(np.clip(quiet_spread, 0.0, 1.0))


def attractor_count(channels: np.ndarray, *, max_states: int = 6) -> int:
    """How many distinguishable states the trajectory settles into.

    K-means over the state cloud with the count chosen by silhouette. One
    cluster means the medium has a single operating point; several means it
    has multiple, which is what lets a field hold a discrete decision.
    """

    channels = np.asarray(channels, dtype=float)[WASHOUT:]
    if len(channels) < 32:
        return 0
    centred = channels - channels.mean(axis=0)
    scale = centred.std(axis=0)
    scale[scale == 0] = 1.0
    data = centred / scale

    best_count, best_score = 1, -1.0
    rng = np.random.default_rng(0)
    for count in range(2, max_states + 1):
        centroids = data[rng.choice(len(data), count, replace=False)]
        labels = np.zeros(len(data), dtype=int)
        for _ in range(25):
            distances = np.linalg.norm(
                data[:, None, :] - centroids[None, :, :], axis=-1
            )
            labels = np.argmin(distances, axis=1)
            for k in range(count):
                if np.any(labels == k):
                    centroids[k] = data[labels == k].mean(axis=0)
        if len(np.unique(labels)) < count:
            continue
        # Silhouette against cluster centroids: cheap, and enough to tell a
        # genuinely split cloud from one that was cut arbitrarily.
        distances = np.linalg.norm(data[:, None, :] - centroids[None, :, :], axis=-1)
        own = distances[np.arange(len(data)), labels]
        other = np.where(
            np.eye(count, dtype=bool)[labels], np.inf, distances
        ).min(axis=1)
        score = float(np.mean((other - own) / np.maximum(other, own)))
        if score > best_score:
            best_count, best_score = count, score
    # Below this the split is not real and the honest answer is one state.
    return best_count if best_score > 0.35 else 1


@dataclass(slots=True)
class NeuralFieldProfile:
    propagation_speed_m_s: float
    propagation_r2: float
    timescale_spread: float
    persistent_state: float
    attractors: int

    def behaves_as_field(self) -> tuple[bool, str]:
        reasons: list[str] = []
        if self.propagation_r2 < 0.3:
            reasons.append(
                f"activity does not propagate (lag-distance r2 {self.propagation_r2:.2f}); "
                "the array is seeing a global mode, not a travelling disturbance"
            )
        if self.timescale_spread < 2.0:
            reasons.append(
                f"single timescale (spread {self.timescale_spread:.2f}); "
                "no separation between fast and slow dynamics"
            )
        if self.persistent_state < 0.1:
            reasons.append(
                f"no persistent state ({self.persistent_state:.2f}); "
                "the medium goes quiet with the drive"
            )
        if reasons:
            return False, "; ".join(reasons)
        return True, (
            f"propagating at {self.propagation_speed_m_s:.3g} m/s, "
            f"{self.timescale_spread:.1f}x timescale spread, "
            f"{self.attractors} distinguishable states"
        )

    def as_dict(self) -> dict[str, Any]:
        ok, reason = self.behaves_as_field()
        return {
            "propagation_speed_m_s": self.propagation_speed_m_s,
            "propagation_r2": round(self.propagation_r2, 4),
            "timescale_spread": round(self.timescale_spread, 4),
            "persistent_state": round(self.persistent_state, 4),
            "attractors": self.attractors,
            "behaves_as_neural_field": ok,
            "verdict": reason,
        }


def profile(
    drive: np.ndarray,
    channels: np.ndarray,
    times_s: np.ndarray,
    positions_m: np.ndarray,
) -> NeuralFieldProfile:
    speed, r2 = propagation_speed(channels, positions_m, times_s)
    return NeuralFieldProfile(
        propagation_speed_m_s=speed,
        propagation_r2=r2,
        timescale_spread=timescale_spread(channels, times_s),
        persistent_state=persistent_state(channels, drive),
        attractors=attractor_count(channels),
    )
