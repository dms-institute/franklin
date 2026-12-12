"""Predict, measure, compare, identify — and know when the model class is wrong.

The loop the whole module is arranged around. A metabolic model's parameters
are mostly borrowed or assumed, so the interesting question is never "does it
fit" — with thousands of adjustable constants it always can — but "is the
disagreement the kind that more fitting would fix".

Three signals distinguish those cases, and the verdict needs two of them,
because each fires for benign reasons alone:

* **Structured residuals.** What the model gets wrong is systematic rather than
  scattered, so there is signal it cannot represent.
* **Drifting parameters.** Each new dataset moves the fit somewhere new, which
  is what a missing mechanism looks like from inside a fitting routine.
* **Stalled error.** Refitting has stopped helping.

The refusal that keeps this honest is in ``compare``: a prediction may only be
scored against a *measured* value. Comparing simulation to simulation is the
easiest way to build a loop that reports agreement forever.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..core.provenance import Evidence, EvidenceAudit, Parameter


@dataclass(slots=True)
class Observation:
    """Something measured, with the conditions it was measured under."""

    quantity: str
    value: float
    unit: str
    sigma: float
    source: str
    conditions: dict[str, float] = field(default_factory=dict)

    def as_parameter(self) -> Parameter:
        return Parameter(
            self.quantity, self.value, self.unit,
            Evidence.MEASURED_IN_ORGANISM, source=self.source, sigma=self.sigma,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "quantity": self.quantity, "value": self.value, "unit": self.unit,
            "sigma": self.sigma, "source": self.source,
            "conditions": dict(self.conditions),
        }


@dataclass(slots=True)
class Comparison:
    quantity: str
    predicted: float
    observed: float
    sigma: float
    z_score: float
    agrees: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "quantity": self.quantity,
            "predicted": round(self.predicted, 6),
            "observed": round(self.observed, 6),
            "sigma": self.sigma,
            "z_score": round(self.z_score, 3),
            "agrees": self.agrees,
        }


def compare(
    predicted: float, observation: Observation, *, sigmas: float = 2.0
) -> Comparison:
    """Hold a prediction against a measurement.

    ``Observation`` exists as a distinct type precisely so this cannot be
    handed a simulated value by accident — the refusal is structural rather
    than a runtime check that someone can forget.
    """

    if observation.sigma <= 0.0:
        raise ValueError(
            f"observation of {observation.quantity!r} has no uncertainty; a "
            "measurement without one cannot agree or disagree with anything"
        )
    z = abs(predicted - observation.value) / observation.sigma
    return Comparison(
        quantity=observation.quantity, predicted=predicted,
        observed=observation.value, sigma=observation.sigma,
        z_score=z, agrees=z <= sigmas,
    )


def residual_whiteness(residual: np.ndarray, *, max_lag: int = 12) -> float:
    """Ljung-Box-style statistic mapped to [0, 1]; 1 means unstructured.

    Structure left in a residual is the model's missing mechanism showing
    through, which is why this is the signal that most directly says the *form*
    is wrong rather than the constants.
    """

    residual = np.asarray(residual, dtype=float).ravel()
    n = len(residual)
    if n < 8:
        return 1.0
    max_lag = min(max_lag, max(2, n // 4))
    centred = residual - residual.mean()
    denominator = float(np.sum(centred**2))
    if denominator <= 0.0:
        return 1.0
    statistic = 0.0
    for lag in range(1, max_lag + 1):
        rho = float(np.sum(centred[lag:] * centred[:-lag]) / denominator)
        statistic += rho**2 / max(n - lag, 1)
    statistic *= n * (n + 2)
    return float(math.exp(-max(0.0, statistic - max_lag) / max(max_lag, 1)))


@dataclass(slots=True)
class RealityLoop:
    """History across cycles, which is what the verdict is computed over."""

    parameter_history: list[dict[str, float]] = field(default_factory=list)
    error_history: list[float] = field(default_factory=list)
    whiteness_history: list[float] = field(default_factory=list)
    comparisons: list[list[Comparison]] = field(default_factory=list)

    def cycle(
        self,
        *,
        predictions: dict[str, float],
        observations: list[Observation],
        parameters: dict[str, float],
        residual: np.ndarray | None = None,
    ) -> dict[str, Any]:
        """One turn: compare, record, and re-issue the verdict."""

        rows = [
            compare(predictions[obs.quantity], obs)
            for obs in observations
            if obs.quantity in predictions
        ]
        if not rows:
            raise ValueError(
                "no observation matched a prediction; nothing was tested"
            )
        errors = np.array([r.z_score for r in rows])
        error = float(np.sqrt(np.mean(errors**2)))
        whiteness = (
            residual_whiteness(residual) if residual is not None
            else residual_whiteness(np.array([r.predicted - r.observed for r in rows]))
        )
        self.parameter_history.append(dict(parameters))
        self.error_history.append(error)
        self.whiteness_history.append(whiteness)
        self.comparisons.append(rows)
        return {
            "comparisons": [r.as_dict() for r in rows],
            "rms_z": round(error, 4),
            "whiteness": round(whiteness, 4),
            "verdict": self.verdict(),
        }

    def drifting(self, *, tolerance: float = 0.25) -> bool:
        if len(self.parameter_history) < 3:
            return False
        for key in self.parameter_history[-1]:
            series = [row.get(key, math.nan) for row in self.parameter_history[-3:]]
            if any(math.isnan(v) for v in series):
                continue
            scale = max(abs(float(np.mean(series))), 1e-12)
            if float(np.std(series)) / scale > tolerance:
                return True
        return False

    def stalled(self, *, improvement: float = 0.05) -> bool:
        if len(self.error_history) < 3:
            return False
        recent = self.error_history[-3:]
        if recent[0] <= 0.0:
            return False
        return (recent[0] - min(recent[1:])) / recent[0] < improvement

    def structured(self, *, threshold: float = 0.5) -> bool:
        return bool(self.whiteness_history) and self.whiteness_history[-1] < threshold

    def verdict(self) -> dict[str, Any]:
        signals = {
            "residuals_structured": self.structured(),
            "parameters_drifting": self.drifting(),
            "error_stalled": self.stalled(),
        }
        count = sum(signals.values())
        if count >= 2:
            conclusion = "model_class_inadequate"
            advice = (
                "two or more structural signals are firing: refitting this form "
                "will not close the gap. Add the missing mechanism — a pathway, "
                "a constraint, a regulatory layer — rather than fitting further"
            )
        elif count == 1:
            conclusion = "watch"
            advice = (
                "one structural signal is firing, which happens for benign "
                "reasons; take another dataset before concluding"
            )
        else:
            conclusion = "parameters_sufficient"
            advice = "residuals unstructured and error still falling; keep fitting"
        return {
            "conclusion": conclusion,
            "signals": signals,
            "advice": advice,
            "cycles": len(self.error_history),
            "error_history": [round(v, 4) for v in self.error_history],
        }

    def audit(self, observations: list[Observation]) -> EvidenceAudit:
        return EvidenceAudit(
            result="reality_correction",
            parameters=[o.as_parameter() for o in observations],
        )
