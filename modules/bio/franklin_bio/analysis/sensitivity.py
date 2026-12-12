"""Which parameters actually matter, weighted by how badly they are known.

A whole-cell model has thousands of parameters and most are borrowed or
assumed. That is usually reported as a caveat and then ignored, because the
alternative — measure everything — is not available.

But the caveat is not uniform. Most parameters barely move any prediction, and
a handful dominate. The question worth answering is therefore not "how many
parameters are weak" but **"are the parameters this answer depends on the weak
ones"** — and that is computable.

Two quantities per parameter:

* **Influence** — how much the prediction moves per fractional change. Local,
  one-at-a-time, which is the right first pass and does not capture
  interactions.
* **Exposure** — influence multiplied by the parameter's own relative
  uncertainty. This is the ranking that matters: a hugely influential parameter
  measured to 1% contributes less error than a moderately influential one that
  was guessed.

Cross-referenced against evidence tier, the output is a short list: the
parameters that both dominate the answer and are least defensible. That list is
a measurement plan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from ..core.provenance import Evidence, Parameter
from ..data.pack import DataPack

#: Fractional perturbation when a parameter has no stated uncertainty. Small
#: enough to stay local, large enough to clear solver noise.
DEFAULT_STEP = 0.05

#: Relative uncertainty assumed for a parameter that never declared one. Not
#: zero, and not infinite: unknown uncertainty on a bounded biological rate is
#: better represented as "could be a factor of two out" than as "perfect" or
#: "unusable".
UNKNOWN_RELATIVE_SIGMA = 1.0


@dataclass(slots=True)
class SensitivityEntry:
    parameter: str
    evidence: Evidence
    source_organism: str
    nominal: float
    influence: float
    relative_sigma: float
    exposure: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "parameter": self.parameter,
            "evidence": self.evidence.name,
            "source_organism": self.source_organism,
            "nominal": self.nominal,
            "influence": round(self.influence, 6),
            "relative_sigma": round(self.relative_sigma, 4),
            "exposure": round(self.exposure, 6),
        }


@dataclass(slots=True)
class SensitivityReport:
    prediction: str
    baseline: float
    entries: list[SensitivityEntry] = field(default_factory=list)

    def ranked(self) -> list[SensitivityEntry]:
        return sorted(self.entries, key=lambda e: e.exposure, reverse=True)

    def dominant(self, *, fraction: float = 0.9) -> list[SensitivityEntry]:
        """Smallest set of parameters accounting for most of the exposure."""

        ranked = self.ranked()
        total = sum(e.exposure for e in ranked)
        if total <= 0.0:
            return []
        running, out = 0.0, []
        for entry in ranked:
            out.append(entry)
            running += entry.exposure
            if running >= fraction * total:
                break
        return out

    def measurement_plan(self) -> list[str]:
        """Parameters worth measuring: high exposure and weak evidence.

        The actionable output. Measuring a parameter that already dominates the
        answer and rests on an assumption is the cheapest way to make a model
        more trustworthy; measuring a well-known parameter with no influence
        is a way to feel busy.
        """

        return [
            entry.parameter
            for entry in self.dominant()
            if entry.evidence >= Evidence.ESTIMATED
        ]

    def verdict(self) -> str:
        dominant = self.dominant()
        if not dominant:
            return f"{self.prediction} is insensitive to every parameter varied"
        weak = [e for e in dominant if e.evidence >= Evidence.ESTIMATED]
        lead = dominant[0]
        text = (
            f"{self.prediction} is dominated by {len(dominant)} of "
            f"{len(self.entries)} parameters, led by {lead.parameter} "
            f"({lead.evidence.label})"
        )
        if weak:
            text += (
                f"; {len(weak)} of those rest on estimated-or-weaker evidence "
                f"and are the ones worth measuring: {', '.join(e.parameter for e in weak[:5])}"
            )
        else:
            text += "; all of them rest on measured evidence"
        return text

    def as_dict(self) -> dict[str, Any]:
        return {
            "prediction": self.prediction,
            "baseline": round(self.baseline, 6),
            "n_parameters": len(self.entries),
            "dominant": [e.as_dict() for e in self.dominant()],
            "measurement_plan": self.measurement_plan(),
            "verdict": self.verdict(),
        }


def _relative_sigma(parameter: Parameter) -> float:
    value = parameter.relative_sigma()
    if math.isinf(value) or value <= 0.0:
        return UNKNOWN_RELATIVE_SIGMA
    return value


def flux_bound_sensitivity(
    pack: DataPack,
    predict: Callable[[DataPack], float],
    *,
    prediction: str = "growth_rate",
    step: float = DEFAULT_STEP,
    only_active: bool = True,
) -> SensitivityReport:
    """Perturb each flux bound and measure the prediction's response.

    ``only_active`` restricts the sweep to bounds that are actually binding or
    carrying flux. Perturbing a bound of 1000 on a reaction running at 3 moves
    nothing and would pad the report with zeros, drowning the entries that
    matter.
    """

    import copy

    baseline = predict(pack)
    entries: list[SensitivityEntry] = []

    for key, parameter in sorted(pack.parameters.items()):
        reaction_id, side = key.rsplit(".", 1)
        if parameter.value == 0.0:
            continue
        if only_active and abs(parameter.value) >= 1000.0:
            # An open bound; only interesting if it is genuinely binding, which
            # is checked by perturbing it downward rather than assuming.
            probe = copy.deepcopy(pack)
            setattr(probe.reaction(reaction_id), side, parameter.value * 0.5)
            if abs(predict(probe) - baseline) < 1e-9:
                continue

        perturbed = copy.deepcopy(pack)
        setattr(
            perturbed.reaction(reaction_id), side, parameter.value * (1.0 + step)
        )
        moved = predict(perturbed)
        influence = (
            abs((moved - baseline) / baseline / step) if baseline != 0.0 else 0.0
        )
        sigma = _relative_sigma(parameter)
        entries.append(
            SensitivityEntry(
                parameter=key,
                evidence=parameter.evidence,
                source_organism=parameter.source_organism,
                nominal=parameter.value,
                influence=influence,
                relative_sigma=sigma,
                exposure=influence * sigma,
            )
        )

    return SensitivityReport(
        prediction=prediction, baseline=baseline, entries=entries
    )
