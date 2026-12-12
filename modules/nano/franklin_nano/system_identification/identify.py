"""Fitting the model to reality, and knowing when the model is the problem.

Section 10. The loop is predict, measure, compare, identify, update, repeat —
and the part that makes it more than curve fitting is the last clause of the
spec: *when simulation repeatedly fails, infer that the model class itself may
be incomplete rather than merely fitting parameters indefinitely*.

That inference needs a criterion, or it never fires. Three signals here, and a
verdict that only escalates to "the model class is wrong" when refitting has
demonstrably stopped helping:

* **Residual structure.** If what the model gets wrong is autocorrelated, the
  residual is signal the model cannot represent. White residuals mean the
  model has extracted what is there and the rest is noise.
* **Parameter drift.** If each new experiment moves the fitted parameters
  outside the previous fit's confidence interval, the parameters are absorbing
  a structural error — a model with a missing term will keep "recalibrating"
  rather than converging.
* **Error floor.** If successive refits stop reducing held-out error, more
  data is not the answer.

Any one of these can happen for benign reasons; the verdict requires two.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from ..core.provenance import Provenance, Quantity


@dataclass(slots=True)
class Comparison:
    """One prediction held against one measurement."""

    observable: str
    predicted: Quantity
    observed: Quantity
    agrees: bool
    z_score: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "observable": self.observable,
            "predicted": self.predicted.value,
            "observed": self.observed.value,
            "unit": self.observed.unit,
            "agrees": self.agrees,
            "z_score": round(self.z_score, 3),
        }


def compare(predicted: Quantity, observed: Quantity, observable: str) -> Comparison:
    """Hold a prediction against a measurement.

    Refuses to score a "measurement" that is not one. Comparing a simulated
    prediction against a simulated observation is the failure mode that makes
    a reality loop unfalsifiable, and it is easy to reach by accident once
    both sides are :class:`Quantity` objects with the same unit.
    """

    if observed.provenance is not Provenance.MEASURED:
        raise ValueError(
            f"cannot validate against a {observed.provenance.value!r} value for "
            f"{observable!r}; reality-correction compares predictions against "
            "measurements, and a simulated 'observation' would make agreement "
            "automatic"
        )
    spread = math.hypot(predicted.sigma or 0.0, observed.sigma or 0.0)
    if spread <= 0.0:
        z = math.inf
    else:
        z = abs(predicted.value - observed.value) / spread
    return Comparison(
        observable=observable,
        predicted=predicted,
        observed=observed,
        agrees=predicted.agrees_with(observed),
        z_score=z,
    )


def residual_whiteness(residual: np.ndarray, *, max_lag: int = 20) -> float:
    """Ljung-Box-style statistic normalised to [0, 1]; 1 means white.

    Structure left in the residual is the model's missing physics showing
    through, so this is the signal that most directly says "the form is
    wrong" rather than "the constants are wrong".
    """

    residual = np.asarray(residual, dtype=float).ravel()
    n = len(residual)
    if n < 4 * max_lag:
        max_lag = max(2, n // 4)
    if n < 8:
        return 1.0
    centred = residual - residual.mean()
    denominator = float(np.sum(centred**2))
    if denominator <= 0.0:
        return 1.0
    statistic = 0.0
    for lag in range(1, max_lag + 1):
        rho = float(np.sum(centred[lag:] * centred[:-lag]) / denominator)
        statistic += rho**2 / max(n - lag, 1)
    statistic *= n * (n + 2)
    # Map against the chi-square mean (= dof) so ~1 means "as white as noise".
    return float(np.exp(-max(0.0, statistic - max_lag) / max(max_lag, 1)))


@dataclass(slots=True)
class IdentificationState:
    """History across refits, which is what the verdict is computed over."""

    parameter_history: list[dict[str, float]] = field(default_factory=list)
    error_history: list[float] = field(default_factory=list)
    whiteness_history: list[float] = field(default_factory=list)

    def record(
        self, parameters: dict[str, float], error: float, whiteness: float
    ) -> None:
        self.parameter_history.append(dict(parameters))
        self.error_history.append(float(error))
        self.whiteness_history.append(float(whiteness))

    def drifting(self, *, tolerance: float = 0.25) -> bool:
        """Whether parameters keep moving instead of settling."""

        if len(self.parameter_history) < 3:
            return False
        keys = self.parameter_history[-1].keys()
        for key in keys:
            series = [row.get(key, math.nan) for row in self.parameter_history[-3:]]
            if any(math.isnan(v) for v in series):
                continue
            scale = max(abs(np.mean(series)), 1e-12)
            if float(np.std(series)) / scale > tolerance:
                return True
        return False

    def stalled(self, *, improvement: float = 0.05) -> bool:
        """Whether refitting has stopped reducing error."""

        if len(self.error_history) < 3:
            return False
        recent = self.error_history[-3:]
        best_early = recent[0]
        if best_early <= 0.0:
            return False
        return (best_early - min(recent[1:])) / best_early < improvement

    def structured_residuals(self, *, threshold: float = 0.5) -> bool:
        if not self.whiteness_history:
            return False
        return self.whiteness_history[-1] < threshold

    def verdict(self) -> dict[str, Any]:
        """Parameters wrong, or model class wrong?"""

        signals = {
            "residuals_structured": self.structured_residuals(),
            "parameters_drifting": self.drifting(),
            "error_stalled": self.stalled(),
        }
        count = sum(1 for value in signals.values() if value)
        if count >= 2:
            conclusion = "model_class_inadequate"
            advice = (
                "two or more structural signals are firing: refitting the same "
                "form will not close the gap. Add the missing mechanism, or "
                "descend a rung to derive it, rather than fitting further."
            )
        elif count == 1:
            conclusion = "watch"
            advice = (
                "one structural signal is firing, which happens for benign "
                "reasons too. Take another experiment before concluding."
            )
        else:
            conclusion = "parameters_sufficient"
            advice = "residuals are unstructured and the fit is settling; keep fitting."
        return {
            "conclusion": conclusion,
            "signals": signals,
            "advice": advice,
            "refits": len(self.error_history),
            "error_history": [round(v, 5) for v in self.error_history],
            "whiteness_history": [round(v, 4) for v in self.whiteness_history],
        }


def fit_parameters(
    simulate_fn: Callable[[dict[str, float]], np.ndarray],
    observed: np.ndarray,
    initial: dict[str, float],
    bounds: dict[str, tuple[float, float]],
    *,
    iterations: int = 40,
    seed: int = 0,
) -> tuple[dict[str, float], float, np.ndarray]:
    """Fit coefficients by coordinate descent over a bounded box.

    Deliberately derivative-free and deliberately small. The simulator is
    stochastic and expensive, so a gradient method would spend its budget
    estimating gradients through noise; a few dozen well-chosen evaluations of
    a coordinate search is a better use of the same calls.
    """

    observed = np.asarray(observed, dtype=float)
    rng = np.random.default_rng(seed)
    current = dict(initial)

    def loss(parameters: dict[str, float]) -> tuple[float, np.ndarray]:
        prediction = np.asarray(simulate_fn(parameters), dtype=float)
        n = min(len(prediction), len(observed))
        residual = prediction[:n] - observed[:n]
        scale = float(np.var(observed[:n])) or 1.0
        return float(np.mean(residual**2) / scale), residual

    best_loss, best_residual = loss(current)
    keys = list(initial)
    for step in range(iterations):
        key = keys[step % len(keys)]
        low, high = bounds[key]
        # Step size decays across four decades of the parameter range. The
        # original schedule only halved it over the whole run, so the search
        # never refined and landed 11% off a coefficient whose true value the
        # test knew exactly — precise enough to look like it was working, and
        # far too coarse for a routine whose entire job is calibration.
        decay = 9.0 * step / max(iterations - 1, 1)
        span = (high - low) * 0.5 ** (1.0 + decay)
        for direction in (+1.0, -1.0):
            trial = dict(current)
            trial[key] = float(
                np.clip(current[key] + direction * span, low, high)
            )
            value, residual = loss(trial)
            if value < best_loss:
                best_loss, best_residual, current = value, residual, trial
                break
    return current, best_loss, best_residual
