"""Level 5 — the learned surrogate.

The cheapest rung, and the only one whose availability depends on history: a
surrogate exists once enough simulated or measured points exist to train it,
and not before. That is why :meth:`SurrogateBackend.availability` consults a
store rather than returning a constant. An untrained surrogate is not a fast
inaccurate answer, it is no answer, and the planner routes around it.

Its purpose is search. Sweeping a design space at Level 2 costs the particle
integrator per point; sweeping it here costs a matrix multiply, so a thousand
candidates can be ranked and only the promising handful sent back down the
ladder for a real run. The surrogate's job is to be *usefully wrong* — right
about the ordering, honest about its uncertainty, and never the last word.

Uncertainty is reported from the spread of an ensemble fitted on bootstrap
resamples. A surrogate that reported a point estimate would be indistinguishable
from a simulation result once it entered a report, and the planner's tolerance
test would have nothing to bite on.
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

#: Observables the surrogate can stand in for. Deliberately the same names the
#: expensive levels produce — that is what makes them substitutable, and what
#: makes the tolerance test the thing that decides between them.
SURROGATE_OBSERVABLES = frozenset(
    {
        "memory_capacity",
        "nonlinearity_index",
        "effective_dimensionality",
    }
)

#: Points below which a fit is not worth calling a surrogate.
MIN_TRAINING_POINTS = 6


@dataclass(slots=True)
class TrainingSet:
    """Design points and the metrics observed at them."""

    inputs: list[dict[str, float]] = field(default_factory=list)
    outputs: list[dict[str, float]] = field(default_factory=list)

    def add(self, design: dict[str, float], metrics: dict[str, float]) -> None:
        self.inputs.append(dict(design))
        self.outputs.append(dict(metrics))

    def __len__(self) -> int:
        return len(self.inputs)

    def matrix(self, keys: list[str]) -> np.ndarray:
        return np.array([[row.get(k, 0.0) for k in keys] for row in self.inputs])

    def target(self, observable: str) -> np.ndarray:
        return np.array([row.get(observable, math.nan) for row in self.outputs])


class _RandomFeatureRegressor:
    """Ridge regression on random Fourier features.

    Chosen over a neural network because the design spaces here are a handful
    of continuous parameters with a few dozen points in them. At that size a
    random-feature ridge is closed-form, deterministic given its seed, and does
    not need a training loop anyone has to babysit.
    """

    def __init__(self, n_features: int = 96, bandwidth: float = 1.0, seed: int = 0):
        self._n = n_features
        self._bandwidth = bandwidth
        self._rng = np.random.default_rng(seed)
        self._weights: np.ndarray | None = None
        self._omega: np.ndarray | None = None
        self._phase: np.ndarray | None = None
        self._centre: np.ndarray | None = None
        self._scale: np.ndarray | None = None

    def fit(self, features: np.ndarray, target: np.ndarray, *, ridge: float = 1e-3):
        self._centre = features.mean(axis=0)
        scale = features.std(axis=0)
        scale[scale == 0.0] = 1.0
        self._scale = scale
        scaled = (features - self._centre) / self._scale
        self._omega = self._rng.normal(
            0.0, 1.0 / self._bandwidth, (scaled.shape[1], self._n)
        )
        self._phase = self._rng.uniform(0.0, 2.0 * math.pi, self._n)
        design = self._expand(scaled)
        gram = design.T @ design + ridge * np.eye(design.shape[1])
        self._weights = np.linalg.solve(gram, design.T @ target)
        return self

    def _expand(self, scaled: np.ndarray) -> np.ndarray:
        projected = np.cos(scaled @ self._omega + self._phase)
        return np.hstack([projected, np.ones((len(scaled), 1))])

    def predict(self, features: np.ndarray) -> np.ndarray:
        if self._weights is None:
            raise RuntimeError("regressor used before fit")
        scaled = (features - self._centre) / self._scale
        return self._expand(scaled) @ self._weights


class Surrogate:
    """A bootstrap ensemble over one observable."""

    def __init__(self, keys: list[str], observable: str, members: int = 8):
        self.keys = keys
        self.observable = observable
        self._members = members
        self._ensemble: list[_RandomFeatureRegressor] = []
        self._train_spread = 1.0

    def fit(self, data: TrainingSet, *, seed: int = 0) -> "Surrogate":
        features = data.matrix(self.keys)
        target = data.target(self.observable)
        # isfinite, not just isnan: an infinite score from a rejected
        # evaluation survives a NaN filter and then destroys the standardisation.
        keep = np.isfinite(target)
        features, target = features[keep], target[keep]
        if len(features) < MIN_TRAINING_POINTS:
            raise ValueError(
                f"{len(features)} training points is below the {MIN_TRAINING_POINTS} "
                f"needed to fit a surrogate for {self.observable!r}"
            )
        self._train_spread = float(np.std(target)) or 1.0
        rng = np.random.default_rng(seed)
        self._ensemble = []
        for member in range(self._members):
            index = rng.integers(0, len(features), len(features))
            self._ensemble.append(
                _RandomFeatureRegressor(seed=seed + member).fit(
                    features[index], target[index]
                )
            )
        return self

    def predict(self, design: dict[str, float]) -> tuple[float, float]:
        """Return ``(mean, sigma)`` across the ensemble."""

        if not self._ensemble:
            raise RuntimeError("surrogate used before fit")
        row = np.array([[design.get(k, 0.0) for k in self.keys]])
        votes = np.array([m.predict(row)[0] for m in self._ensemble])
        return float(votes.mean()), float(votes.std())

    def relative_sigma(self) -> float:
        """Typical fractional spread, used by the planner before any prediction."""

        return 0.25


class SurrogateStore:
    """Holds trained surrogates for the session.

    Deliberately in-memory and per-ladder. A surrogate trained on one system's
    design space says nothing about another's, and a persistent global cache
    would make it far too easy to answer a question about one material with a
    model fitted to a different one.
    """

    def __init__(self) -> None:
        self._models: dict[str, Surrogate] = {}
        self.data = TrainingSet()
        self.keys: list[str] = []

    def observe(self, design: dict[str, float], metrics: dict[str, float]) -> None:
        self.data.add(design, metrics)
        for key in design:
            if key not in self.keys:
                self.keys.append(key)

    def train(self, observable: str, *, seed: int = 0) -> Surrogate:
        model = Surrogate(self.keys, observable).fit(self.data, seed=seed)
        self._models[observable] = model
        return model

    def trained(self, observable: str) -> Surrogate | None:
        return self._models.get(observable)

    def ready_for(self, observable: str) -> tuple[bool, str]:
        if observable in self._models:
            return True, ""
        if len(self.data) < MIN_TRAINING_POINTS:
            return False, (
                f"surrogate untrained: {len(self.data)} design points observed, "
                f"{MIN_TRAINING_POINTS} needed"
            )
        return False, f"no surrogate fitted for {observable!r} yet"


class SurrogateBackend:
    """Level 5 rung: fast approximate answers over a trained design space."""

    level = Level.SURROGATE
    name = "surrogate:random-feature-ensemble"

    def __init__(self, store: SurrogateStore | None = None) -> None:
        self.store = store or SurrogateStore()

    def produces(self) -> frozenset[str]:
        return SURROGATE_OBSERVABLES

    def requires(self) -> frozenset[str]:
        # Nothing at plan time: a trained surrogate already carries what it needs.
        # Its dependency on the expensive levels was paid when it was trained,
        # and charging it again would hide the very saving it exists to make.
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        if not self.store.keys:
            return False, (
                f"surrogate untrained: no design points observed "
                f"({MIN_TRAINING_POINTS} needed)"
            )
        if len(self.store.data) < MIN_TRAINING_POINTS:
            return False, (
                f"surrogate untrained: {len(self.store.data)} design points "
                f"observed, {MIN_TRAINING_POINTS} needed"
            )
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        return 0.001

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        model = self.store.trained(question.observable)
        return model.relative_sigma() if model else 0.30

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        design = inputs.get("design")
        if design is None:
            raise RuntimeError(
                f"{self.name} needs a 'design' point to evaluate; pass the "
                "parameters the surrogate was trained over"
            )
        model = self.store.trained(question.observable)
        if model is None:
            model = self.store.train(question.observable)
        value, sigma = model.predict(design)
        return {
            question.observable: inferred(
                value, "dimensionless", source=self.name, sigma=sigma
            )
        }
