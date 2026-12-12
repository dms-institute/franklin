"""Characterising a material as a computer.

Given a drive series ``u`` and a multichannel response ``y``, these functions
report what computation the medium is actually performing. They take arrays and
nothing else — no simulation objects, no system — which is what lets the same
functions run against simulated channels and against a DAQ capture without
knowing which is which.

The measurements are the standard reservoir-computing battery, chosen because
they are the ones that distinguish a medium that computes from a medium that
merely responds:

* **Memory capacity** — how much of the input's past a linear readout can
  recover from the present state. A medium with none is a sensor, not a
  reservoir.
* **Nonlinearity** — how much of the response a *linear* model of the input
  cannot explain. A medium that is merely a filter has none, and cannot
  separate classes a linear method could not separate anyway.
* **Effective dimensionality** — how many independent directions the state
  actually explores. Sixteen electrodes reporting one number in sixteen
  disguises is a one-dimensional reservoir.
* **Separability and fading memory** — whether different inputs stay
  distinguishable, and whether identical inputs converge regardless of where
  they started. Fading memory failing means the medium's output depends on
  its own history forever, which makes it unusable rather than powerful.

Every function guards against the failure that makes this whole battery
worthless: a readout fitted and scored on the same samples. Each split trains
on the first portion and reports on held-out samples.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: Fraction of samples used to fit readouts. The rest are held out for scoring.
TRAIN_FRACTION = 0.6

#: Discarded from the head of every series: the medium starts from an arbitrary
#: configuration and its first samples reflect that, not the input.
WASHOUT = 40


def _design(states: np.ndarray) -> np.ndarray:
    """States plus a bias column, standardised.

    Standardising matters here: probe potentials and a conductance differ by
    orders of magnitude, and an unregularised least squares over raw columns
    would be dominated by whichever channel happens to carry the larger unit.
    """

    mean = states.mean(axis=0, keepdims=True)
    scale = states.std(axis=0, keepdims=True)
    scale[scale == 0.0] = 1.0
    scaled = (states - mean) / scale
    return np.column_stack([scaled, np.ones(len(scaled))])


def _ridge_r2(features: np.ndarray, target: np.ndarray, *, alpha: float = 1e-6) -> float:
    """Held-out coefficient of determination for a ridge readout.

    Returns 0.0 rather than a negative number when the readout is worse than
    predicting the mean: a negative capacity has no meaning, and summing
    negative terms into a memory capacity would let noise inflate the total.
    """

    n = len(features)
    cut = int(n * TRAIN_FRACTION)
    if cut < features.shape[1] + 2 or n - cut < 8:
        return 0.0
    train_x, test_x = features[:cut], features[cut:]
    train_y, test_y = target[:cut], target[cut:]

    gram = train_x.T @ train_x + alpha * np.eye(train_x.shape[1])
    try:
        weights = np.linalg.solve(gram, train_x.T @ train_y)
    except np.linalg.LinAlgError:
        weights = np.linalg.lstsq(train_x, train_y, rcond=None)[0]

    prediction = test_x @ weights
    residual = float(np.sum((test_y - prediction) ** 2))
    total = float(np.sum((test_y - test_y.mean()) ** 2))
    if total <= 0.0:
        return 0.0
    return max(0.0, 1.0 - residual / total)


def memory_capacity(
    drive: np.ndarray, states: np.ndarray, *, max_delay: int = 30
) -> tuple[float, list[float]]:
    """Linear memory capacity and the per-delay curve.

    ``MC = sum_k r2(u[t-k] | state[t])`` over held-out samples. The curve is
    returned alongside the total because the shape carries the information the
    scalar loses: a medium with MC 4.0 spread thinly over 30 delays behaves
    quite differently from one with MC 4.0 concentrated in the first four.
    """

    drive = np.asarray(drive, dtype=float)
    states = np.asarray(states, dtype=float)
    curve: list[float] = []
    for delay in range(1, max_delay + 1):
        start = WASHOUT + delay
        if start >= len(drive):
            break
        features = _design(states[start:])
        target = drive[start - delay : len(drive) - delay]
        curve.append(_ridge_r2(features, target))
    return float(sum(curve)), curve


def nonlinearity_index(
    drive: np.ndarray, states: np.ndarray, *, max_delay: int = 12
) -> float:
    """How much of the input's influence on the state is *nonlinear*.

    Two models of the state are fitted from a delay bank of the input: one
    linear, one with quadratic and cubic terms. The index is the share of the
    explained variance that only the nonlinear model reaches::

        (r2_nonlinear - r2_linear) / r2_nonlinear

    The subtraction is the whole point. An earlier version scored simply "what
    the linear model failed to explain", which reported a **perfect 1.0 for a
    medium whose state was pure noise** — nothing explained it, least of all
    the linear model. That is the opposite of the truth, and it would have
    ranked a dead suspension top of a design sweep. Defining the index as a
    *difference between two fits of the same input* makes an uncoupled medium
    score zero, because neither model explains anything.
    """

    drive = np.asarray(drive, dtype=float)
    states = np.asarray(states, dtype=float)
    start = WASHOUT + max_delay
    if start >= len(drive) - 16:
        return 0.0

    delays = [drive[start - d : len(drive) - d] for d in range(max_delay + 1)]
    linear = np.column_stack(delays + [np.ones(len(delays[0]))])
    nonlinear = np.column_stack(
        delays
        + [d**2 for d in delays[:6]]
        + [d**3 for d in delays[:3]]
        + [delays[0] * delays[k] for k in range(1, 4)]
        + [np.ones(len(delays[0]))]
    )

    target_block = states[start:]
    gains: list[float] = []
    for column in range(target_block.shape[1]):
        target = target_block[:, column]
        if target.std() == 0.0:
            continue
        r2_linear = _ridge_r2(linear, target)
        r2_nonlinear = _ridge_r2(nonlinear, target)
        best = max(r2_linear, r2_nonlinear)
        # Below this the input explains essentially nothing, so the difference
        # between two models of it is noise and reporting a ratio of it would
        # manufacture a number out of nothing.
        if best < 0.02:
            gains.append(0.0)
            continue
        gains.append(max(0.0, r2_nonlinear - r2_linear) / best)
    if not gains:
        return 0.0
    return float(np.clip(np.mean(gains), 0.0, 1.0))


def effective_dimensionality(states: np.ndarray) -> float:
    """Participation ratio of the state covariance spectrum.

    ``(sum lambda)^2 / sum(lambda^2)`` — the number of directions the state
    genuinely explores, which is at most the channel count and is usually far
    less. This is the metric that catches an electrode array reporting one
    signal several times over.
    """

    states = np.asarray(states, dtype=float)[WASHOUT:]
    if len(states) < 4:
        return 0.0
    centred = states - states.mean(axis=0, keepdims=True)
    scale = centred.std(axis=0, keepdims=True)
    scale[scale == 0.0] = 1.0
    centred = centred / scale
    eigenvalues = np.linalg.eigvalsh(np.cov(centred, rowvar=False))
    eigenvalues = np.clip(eigenvalues, 0.0, None)
    denominator = float(np.sum(eigenvalues**2))
    if denominator <= 0.0:
        return 0.0
    return float(np.sum(eigenvalues) ** 2 / denominator)


def separability(states_a: np.ndarray, states_b: np.ndarray) -> float:
    """Separation between responses to two different inputs, in state units.

    Distance between the two trajectories' centroids, normalised by their
    within-trajectory spread. Below about 1 the two responses overlap and no
    readout will tell the inputs apart.
    """

    a = np.asarray(states_a, dtype=float)[WASHOUT:]
    b = np.asarray(states_b, dtype=float)[WASHOUT:]
    if len(a) < 4 or len(b) < 4:
        return 0.0
    gap = np.linalg.norm(a.mean(axis=0) - b.mean(axis=0))
    spread = 0.5 * (
        np.linalg.norm(a.std(axis=0)) + np.linalg.norm(b.std(axis=0))
    )
    if spread <= 0.0:
        return 0.0
    return float(gap / spread)


def fading_memory(states_a: np.ndarray, states_b: np.ndarray) -> float:
    """Whether two different starting states converge under the same input.

    Returns the fraction by which their separation shrinks from the first
    quarter of the record to the last. Positive means the medium forgets where
    it started, which is the echo-state property and a precondition for the
    medium being usable at all. Zero or negative means initial conditions
    persist indefinitely.
    """

    a = np.asarray(states_a, dtype=float)
    b = np.asarray(states_b, dtype=float)
    n = min(len(a), len(b))
    if n < 16:
        return 0.0
    distance = np.linalg.norm(a[:n] - b[:n], axis=1)
    quarter = max(4, n // 4)
    early = float(distance[:quarter].mean())
    late = float(distance[-quarter:].mean())
    if early <= 0.0:
        return 0.0
    return float(np.clip((early - late) / early, -1.0, 1.0))


def noise_robustness(
    drive: np.ndarray, states: np.ndarray, *, level: float = 0.02, seed: int = 0
) -> float:
    """Fraction of memory capacity surviving added measurement noise."""

    clean, _ = memory_capacity(drive, states)
    if clean <= 0.0:
        return 0.0
    rng = np.random.default_rng(seed)
    scale = states.std(axis=0, keepdims=True)
    noisy = states + rng.normal(0.0, level, states.shape) * scale
    dirty, _ = memory_capacity(drive, noisy)
    return float(np.clip(dirty / clean, 0.0, 1.0))


def bandwidth_hz(states: np.ndarray, times_s: np.ndarray) -> float:
    """Frequency below which 90% of the state's spectral power sits."""

    states = np.asarray(states, dtype=float)[WASHOUT:]
    times_s = np.asarray(times_s, dtype=float)[WASHOUT:]
    if len(states) < 16:
        return 0.0
    dt = float(np.mean(np.diff(times_s)))
    if dt <= 0.0:
        return 0.0
    centred = states - states.mean(axis=0, keepdims=True)
    spectrum = np.abs(np.fft.rfft(centred, axis=0)) ** 2
    power = spectrum.sum(axis=1)
    frequencies = np.fft.rfftfreq(len(centred), dt)
    total = power.sum()
    if total <= 0.0:
        return 0.0
    cumulative = np.cumsum(power) / total
    index = int(np.searchsorted(cumulative, 0.90))
    index = min(index, len(frequencies) - 1)
    return float(frequencies[index])


def energy_per_sample_j(
    drive: np.ndarray, conductance: np.ndarray, times_s: np.ndarray
) -> float:
    """Joules dissipated per observation, from V^2 G dt at the drive electrode."""

    drive = np.asarray(drive, dtype=float)
    conductance = np.asarray(conductance, dtype=float)
    times_s = np.asarray(times_s, dtype=float)
    if len(times_s) < 2:
        return 0.0
    dt = float(np.mean(np.diff(times_s)))
    n = min(len(drive), len(conductance))
    return float(np.mean(drive[:n] ** 2 * conductance[:n]) * dt)


@dataclass(slots=True)
class ComputationalProfile:
    """The full battery, as one record."""

    memory_capacity: float
    memory_curve: list[float] = field(default_factory=list)
    nonlinearity: float = 0.0
    effective_dimensionality: float = 0.0
    fading_memory: float = 0.0
    separability: float = 0.0
    noise_robustness: float = 0.0
    bandwidth_hz: float = 0.0
    energy_per_sample_j: float = 0.0
    n_channels: int = 0
    n_samples: int = 0

    def computes(self) -> tuple[bool, str]:
        """Whether this medium can serve as a reservoir at all.

        Three independent ways to fail, and each is fatal on its own — which is
        why this returns a reason rather than a score. A medium can have
        excellent memory and be useless because every channel says the same
        thing.
        """

        if self.fading_memory <= 0.05:
            return False, (
                f"no fading memory ({self.fading_memory:.3f}): the medium never "
                "forgets its initial state, so its output is not a function of "
                "the input"
            )
        if self.memory_capacity < 0.5:
            return False, (
                f"memory capacity {self.memory_capacity:.2f}: too little of the "
                "input history is recoverable to compute anything over time"
            )
        if self.effective_dimensionality < 1.5:
            return False, (
                f"effective dimensionality {self.effective_dimensionality:.2f}: "
                "the channels are reporting one signal, so the readout has "
                "nothing to combine"
            )
        return True, (
            f"MC {self.memory_capacity:.2f} over {self.effective_dimensionality:.1f} "
            f"effective dimensions, nonlinearity {self.nonlinearity:.2f}"
        )

    def as_dict(self) -> dict[str, Any]:
        usable, reason = self.computes()
        return {
            "memory_capacity": round(self.memory_capacity, 4),
            "memory_curve": [round(v, 4) for v in self.memory_curve],
            "nonlinearity": round(self.nonlinearity, 4),
            "effective_dimensionality": round(self.effective_dimensionality, 4),
            "fading_memory": round(self.fading_memory, 4),
            "separability": round(self.separability, 4),
            "noise_robustness": round(self.noise_robustness, 4),
            "bandwidth_hz": round(self.bandwidth_hz, 3),
            "energy_per_sample_j": self.energy_per_sample_j,
            "memory_per_joule": (
                self.memory_capacity / self.energy_per_sample_j
                if self.energy_per_sample_j > 0.0
                else math.inf
            ),
            "n_channels": self.n_channels,
            "n_samples": self.n_samples,
            "usable_as_reservoir": usable,
            "verdict": reason,
        }


def profile(
    drive: np.ndarray,
    states: np.ndarray,
    times_s: np.ndarray,
    *,
    conductance: np.ndarray | None = None,
    perturbed_states: np.ndarray | None = None,
    contrast_states: np.ndarray | None = None,
) -> ComputationalProfile:
    """Run the whole battery on one record.

    ``perturbed_states`` is the response to the same input from a different
    initial configuration — required for fading memory, since that property is
    about two trajectories and cannot be read off one. ``contrast_states`` is
    the response to a *different* input, needed for separability. Both are
    optional; the corresponding metric reports zero when its second trajectory
    was not supplied, rather than being quietly estimated from one.
    """

    drive = np.asarray(drive, dtype=float)
    states = np.asarray(states, dtype=float)
    total, curve = memory_capacity(drive, states)
    return ComputationalProfile(
        memory_capacity=total,
        memory_curve=curve,
        nonlinearity=nonlinearity_index(drive, states),
        effective_dimensionality=effective_dimensionality(states),
        fading_memory=(
            fading_memory(states, perturbed_states)
            if perturbed_states is not None
            else 0.0
        ),
        separability=(
            separability(states, contrast_states)
            if contrast_states is not None
            else 0.0
        ),
        noise_robustness=noise_robustness(drive, states),
        bandwidth_hz=bandwidth_hz(states, times_s),
        energy_per_sample_j=(
            energy_per_sample_j(drive, conductance, times_s)
            if conductance is not None
            else 0.0
        ),
        n_channels=int(states.shape[1]) if states.ndim > 1 else 1,
        n_samples=int(len(states)),
    )
