"""Level 4 — the reduced dynamical model.

Fits ``x_{k+1} = F(x_k, u_k; theta)`` on a low-dimensional projection of the
measured channels, where ``F`` is affine plus quadratic terms. This becomes
Franklin's working representation of the material: everything above it —
optimisation, surrogate training, control design — runs against this rather
than against the particle integrator.

Two design choices worth stating.

**The projection comes first.** Channels are correlated, and fitting a
quadratic model on eight correlated channels means fitting 45 cross terms to
data that contains maybe three independent directions. Projecting onto the
leading principal components first is what keeps the fit identifiable.

**Free-run error is the number that counts.** One-step prediction error is
easy to make small and says almost nothing — a model that just copies its input
scores well on it. Iterating the model forward without ever seeing the true
state again is what exposes a model that has learned the noise, and it is
reported alongside so the two cannot be confused.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ...core.provenance import inferred
from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level

REDUCED_OBSERVABLES = frozenset({"reduced_model", "one_step_error", "free_run_error"})


@dataclass(slots=True)
class ReducedModel:
    """``x_{k+1} = F(x_k, u_k; theta)`` on a projected state."""

    basis: np.ndarray          # (n_channels, n_modes) projection
    centre: np.ndarray         # (n_channels,) channel means
    scale: np.ndarray          # (n_channels,) channel scales
    theta: np.ndarray          # (n_features, n_modes) fitted coefficients
    n_modes: int
    one_step_error: float
    free_run_error: float
    explained_variance: float
    quadratic: bool = True
    #: Names of the fitted coefficient groups, for reading theta back.
    feature_names: list[str] = field(default_factory=list)

    def project(self, channels: np.ndarray) -> np.ndarray:
        scaled = (np.asarray(channels, dtype=float) - self.centre) / self.scale
        return scaled @ self.basis

    def features(self, state: np.ndarray, drive: np.ndarray) -> np.ndarray:
        return _features(state, drive, quadratic=self.quadratic)

    def step(self, state: np.ndarray, drive: float) -> np.ndarray:
        row = self.features(
            np.atleast_2d(state), np.atleast_1d(np.asarray(drive, dtype=float))
        )
        return (row @ self.theta)[0]

    def simulate(self, state0: np.ndarray, drive: np.ndarray) -> np.ndarray:
        """Free-run: iterate without ever being shown the true state again."""

        out = np.empty((len(drive), self.n_modes), dtype=float)
        state = np.asarray(state0, dtype=float).copy()
        for index, value in enumerate(drive):
            state = self.step(state, float(value))
            out[index] = state
        return out

    def as_dict(self) -> dict[str, Any]:
        return {
            "n_modes": self.n_modes,
            "quadratic": self.quadratic,
            "one_step_error": round(self.one_step_error, 6),
            "free_run_error": round(self.free_run_error, 6),
            "explained_variance": round(self.explained_variance, 6),
            "n_coefficients": int(self.theta.size),
            "feature_names": list(self.feature_names),
        }


def _features(state: np.ndarray, drive: np.ndarray, *, quadratic: bool) -> np.ndarray:
    """Affine terms, the drive, and optionally the quadratic state products."""

    state = np.atleast_2d(state)
    drive = np.asarray(drive, dtype=float).reshape(-1, 1)
    blocks = [state, drive, np.ones((len(state), 1))]
    if quadratic:
        n = state.shape[1]
        products = [
            (state[:, i] * state[:, j]).reshape(-1, 1)
            for i in range(n)
            for j in range(i, n)
        ]
        # State-input coupling: without it the model cannot represent a medium
        # whose response to the drive depends on its own configuration, which
        # is the entire mechanism this material computes by.
        products.extend(
            (state[:, i] * drive[:, 0]).reshape(-1, 1) for i in range(n)
        )
        blocks.extend(products)
    return np.hstack(blocks)


def _feature_names(n_modes: int, *, quadratic: bool) -> list[str]:
    names = [f"x{i}" for i in range(n_modes)] + ["u", "1"]
    if quadratic:
        names += [
            f"x{i}x{j}" for i in range(n_modes) for j in range(i, n_modes)
        ]
        names += [f"x{i}u" for i in range(n_modes)]
    return names


def fit_reduced_model(
    channels: np.ndarray,
    drive: np.ndarray,
    *,
    n_modes: int = 3,
    quadratic: bool = True,
    ridge: float = 1e-6,
    washout: int = 40,
    train_fraction: float = 0.7,
) -> ReducedModel:
    """Fit the reduced model and score it on held-out samples."""

    channels = np.asarray(channels, dtype=float)[washout:]
    drive = np.asarray(drive, dtype=float)[washout:]
    if len(channels) < 32:
        raise ValueError(
            f"need at least 32 samples after washout to fit a reduced model; got {len(channels)}"
        )

    centre = channels.mean(axis=0)
    scale = channels.std(axis=0)
    scale[scale == 0.0] = 1.0
    scaled = (channels - centre) / scale

    # Principal directions of the state, truncated to n_modes.
    _, singular, right = np.linalg.svd(scaled, full_matrices=False)
    n_modes = min(n_modes, right.shape[0])
    basis = right[:n_modes].T
    energy = float(np.sum(singular**2))
    explained = float(np.sum(singular[:n_modes] ** 2) / energy) if energy > 0 else 0.0

    states = scaled @ basis
    # Input alignment: a record's ``channels[t]`` is measured *after*
    # ``drive[t]`` has been applied, so the state reached at t+1 is driven by
    # u[t+1], not u[t]. Pairing state t with drive t — the obvious reading of
    # "x_{k+1} = F(x_k, u_k)" — regresses each state on the *previous* input
    # and fails to fit even an exactly representable linear system, scoring a
    # normalised one-step error of 0.70 where it should be near zero.
    features = _features(states[:-1], drive[1:], quadratic=quadratic)
    targets = states[1:]

    cut = int(len(features) * train_fraction)
    if cut < features.shape[1] + 2:
        raise ValueError(
            f"too few training samples ({cut}) for {features.shape[1]} coefficients"
        )

    gram = features[:cut].T @ features[:cut] + ridge * np.eye(features.shape[1])
    theta = np.linalg.solve(gram, features[:cut].T @ targets[:cut])

    # One-step error on held-out samples.
    prediction = features[cut:] @ theta
    truth = targets[cut:]
    denominator = float(np.var(truth)) or 1.0
    one_step = float(np.mean((prediction - truth) ** 2) / denominator)

    model = ReducedModel(
        basis=basis,
        centre=centre,
        scale=scale,
        theta=theta,
        n_modes=n_modes,
        one_step_error=one_step,
        free_run_error=math.inf,
        explained_variance=explained,
        quadratic=quadratic,
        feature_names=_feature_names(n_modes, quadratic=quadratic),
    )

    # Free-run over the held-out stretch, started from the last true state.
    # Same alignment as the fit: stepping from state ``cut`` consumes the
    # drive that produced state ``cut + 1``.
    free = model.simulate(states[cut], drive[cut + 1 : len(states)])
    horizon = min(len(free), len(truth))
    model.free_run_error = float(
        np.mean((free[:horizon] - truth[:horizon]) ** 2) / denominator
    )
    return model


class ReducedModelBackend:
    """Level 4 rung: identify a compact dynamical model from a trajectory."""

    level = Level.REDUCED
    name = "reduced:polynomial-state-space"

    def __init__(self, *, n_modes: int = 3) -> None:
        self._n_modes = n_modes

    def produces(self) -> frozenset[str]:
        return REDUCED_OBSERVABLES

    def requires(self) -> frozenset[str]:
        return frozenset({"state_trajectory"})

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        # A least-squares solve over a few hundred samples. Effectively free
        # next to the trajectory it consumes, which is the whole reason the
        # ladder prefers to answer here when it can.
        return 0.02

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Cannot be tighter than the data it was fitted to; the particle level
        # floors around 6%, and the projection loses a little more.
        return 0.09

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        trajectory = inputs.get("state_trajectory")
        if trajectory is None:
            raise RuntimeError(
                f"{self.name} requires 'state_trajectory'; the planner should "
                "have scheduled a level that produces one"
            )
        model = fit_reduced_model(
            trajectory.channels, trajectory.drive_v, n_modes=self._n_modes
        )
        return {
            "reduced_model": model,
            "one_step_error": inferred(
                model.one_step_error, "normalised_mse", source=self.name
            ),
            "free_run_error": inferred(
                model.free_run_error, "normalised_mse", source=self.name
            ),
        }
