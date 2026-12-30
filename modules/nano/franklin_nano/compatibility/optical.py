"""Design gates for a swarm of optical sensors and emitters.

These are the constraints that decide whether an optical nanoparticle swarm is
viable, expressed as checks that return a typed finding rather than a score.
They exist because the binding constraints on such a system are not the ones
intuition reaches for first.

Placement precision, for instance, is usually the first worry and is usually
fine: FRET's sixth-power falloff is forgiving compared with the exponential of
tunnelling. What actually binds is narrower and less obvious —

* **How many channels you can tell apart.** Carbon dots emit broadly, often
  80-120 nm FWHM with excitation-dependent peaks. Broad bands overlap, and
  overlapping bands are not separate addresses however differently they are
  labelled. This is the real ceiling on optical multiplexing.
* **Whether the light gets out.** Most carbon dots emit blue-green, and
  blue-green does not travel through tissue. An emitter that cannot be read at
  depth is not a sensor, whatever its quantum yield.
* **How long it lasts.** Photobleaching sets a total photon budget, and that
  budget divided by the readout rate is the experiment's lifetime.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..simulation.photophysics.transfer import SpectralChannel

#: Effective attenuation coefficient of brain tissue, 1/mm, by wavelength band.
#: Scattering-dominated in the visible, falling into the near-infrared windows.
#: Order-of-magnitude literature values; a design that depends on the precise
#: number should measure its own in the tissue it targets.
TISSUE_ATTENUATION_PER_MM: tuple[tuple[float, float], ...] = (
    (450.0, 8.0),
    (550.0, 5.0),
    (650.0, 2.5),
    (750.0, 1.6),
    (850.0, 1.3),
    (1000.0, 1.1),
    (1300.0, 0.8),
    (1600.0, 1.0),
)


def attenuation_per_mm(wavelength_nm: float) -> float:
    """Interpolated tissue attenuation at a wavelength."""

    points = np.array([row[0] for row in TISSUE_ATTENUATION_PER_MM])
    values = np.array([row[1] for row in TISSUE_ATTENUATION_PER_MM])
    return float(np.interp(wavelength_nm, points, values))


def penetration_depth_mm(wavelength_nm: float) -> float:
    """Depth at which intensity falls to 1/e."""

    return 1.0 / attenuation_per_mm(wavelength_nm)


@dataclass(slots=True)
class Finding:
    """One design constraint, and whether it is met."""

    check: str
    passed: bool
    detail: str
    measured: float | None = None
    required: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "passed": self.passed,
            "detail": self.detail,
            "measured": self.measured,
            "required": self.required,
        }


def check_spectral_multiplexing(
    channels: list[SpectralChannel], *, max_overlap: float = 0.25
) -> Finding:
    """How many of the declared channels are actually distinguishable.

    Two emitters whose bands overlap heavily are one address, not two. This
    counts a greedy maximal set whose members are all mutually separable, which
    is the number of independent handles the swarm really offers.
    """

    if len(channels) < 2:
        return Finding(
            check="spectral_multiplexing",
            passed=True,
            detail=f"{len(channels)} channel(s); nothing to separate",
            measured=float(len(channels)),
        )

    ordered = sorted(channels, key=lambda c: c.emission_nm)
    kept: list[SpectralChannel] = []
    for candidate in ordered:
        if all(candidate.overlaps(other) <= max_overlap for other in kept):
            kept.append(candidate)

    worst = max(
        (
            (a.overlaps(b), a.name, b.name)
            for i, a in enumerate(ordered)
            for b in ordered[i + 1 :]
        ),
        default=(0.0, "", ""),
    )
    passed = len(kept) == len(channels)
    return Finding(
        check="spectral_multiplexing",
        passed=passed,
        detail=(
            f"{len(kept)} of {len(channels)} channels are mutually separable at "
            f"overlap <= {max_overlap:.2f}"
            + (
                f"; worst pair {worst[1]}/{worst[2]} overlaps {worst[0]:.2f}"
                if not passed
                else ""
            )
        ),
        measured=float(len(kept)),
        required=float(len(channels)),
    )


def check_tissue_penetration(
    channels: list[SpectralChannel], *, required_depth_mm: float = 2.0
) -> Finding:
    """Whether emission can be read at the depth the application needs.

    The constraint most likely to kill a carbon-dot design outright: typical
    carbon dots emit in the blue-green, where brain tissue attenuates by an
    order of magnitude within a millimetre.
    """

    if not channels:
        return Finding("tissue_penetration", False, "no channels declared")
    depths = {c.name: penetration_depth_mm(c.emission_nm) for c in channels}
    worst_name = min(depths, key=depths.get)
    worst = depths[worst_name]
    passed = worst >= required_depth_mm
    detail = "; ".join(
        f"{name} at {c.emission_nm:.0f} nm reaches {depths[name]:.2f} mm"
        for name, c in ((c.name, c) for c in channels)
    )
    return Finding(
        check="tissue_penetration",
        passed=passed,
        detail=(
            detail
            + (
                f" -- {worst_name} falls short of the {required_depth_mm:.1f} mm "
                "required; shift emission into the near-infrared windows"
                if not passed
                else ""
            )
        ),
        measured=round(worst, 3),
        required=required_depth_mm,
    )


def check_photon_budget(
    *,
    photons_before_bleaching: float,
    readout_photons_per_sample: float,
    samples_required: float,
) -> Finding:
    """Whether the emitter survives the experiment it is being asked to run."""

    demanded = readout_photons_per_sample * samples_required
    passed = photons_before_bleaching >= demanded
    lifetime_samples = photons_before_bleaching / max(readout_photons_per_sample, 1e-9)
    return Finding(
        check="photon_budget",
        passed=passed,
        detail=(
            f"emitter supports {lifetime_samples:.0f} samples before bleaching; "
            f"{samples_required:.0f} requested"
        ),
        measured=lifetime_samples,
        required=samples_required,
    )


def check_scaffold_placement(
    *,
    placement_sigma_nm: float,
    nominal_separation_nm: float,
    forster_nm: float,
    readout_mode: str = "single_particle",
    ensemble_size: int = 1,
) -> Finding:
    """Whether the scaffold is precise enough for the coupling mechanism.

    Passes comfortably for FRET at realistic origami precision, and is included
    precisely because it is the check people expect to fail. Reporting it as
    passed, with the tunnelling comparison alongside, is what tells a designer
    the mechanism choice was the decision that mattered.
    """

    from ..simulation.photophysics.transfer import placement_tolerance

    tolerance = placement_tolerance(
        placement_sigma_nm=placement_sigma_nm,
        nominal_separation_nm=nominal_separation_nm,
        forster_nm=forster_nm,
        readout_mode=readout_mode,
        ensemble_size=ensemble_size,
    )
    passed, reason = tolerance.verdict()
    return Finding(
        check="scaffold_placement",
        passed=passed,
        detail=reason,
        measured=round(tolerance.effective_decades(), 3),
        required=1.0,
    )


def check_photodamage(
    *,
    singlet_oxygen_yield: float,
    scaffold: str = "dna",
    max_yield: float = 0.05,
) -> Finding:
    """Whether a photoexcited emitter will destroy the scaffold holding it.

    Carbon dots are studied as photodynamic-therapy agents, which is another
    way of saying they generate reactive oxygen species under illumination.
    On a DNA scaffold that is a self-damaging design: the emitter degrades the
    structure that positions it, and the failure appears as slow drift in the
    optical readout rather than as an obvious break.
    """

    vulnerable = scaffold.lower() in {"dna", "rna", "origami", "protein"}
    passed = (not vulnerable) or singlet_oxygen_yield <= max_yield
    return Finding(
        check="photodamage",
        passed=passed,
        detail=(
            f"singlet-oxygen yield {singlet_oxygen_yield:.3f} against a "
            f"{scaffold} scaffold"
            + (
                f"; above the {max_yield:.3f} threshold, the emitter degrades its "
                "own scaffold under illumination (add a triplet quencher, or "
                "move to a non-oxidisable scaffold)"
                if not passed
                else ""
            )
        ),
        measured=singlet_oxygen_yield,
        required=max_yield if vulnerable else None,
    )


def check_timescale_separation(
    *,
    reconfiguration_s: float,
    readout_s: float,
    minimum_ratio: float = 100.0,
) -> Finding:
    """Whether slow reconfiguration and fast readout are cleanly separated.

    A DNA scaffold reconfigures in seconds; optical readout takes nanoseconds
    to milliseconds. That gap is a feature — slow programmable structure, fast
    operation — but only if it is wide enough that the structure is effectively
    static during a measurement.
    """

    ratio = reconfiguration_s / max(readout_s, 1e-15)
    passed = ratio >= minimum_ratio
    return Finding(
        check="timescale_separation",
        passed=passed,
        detail=(
            f"reconfiguration is {ratio:.0f}x slower than readout"
            + (
                "; too close, so the structure moves during a measurement and the "
                "readout mixes configuration with signal"
                if not passed
                else "; structure is static within a measurement"
            )
        ),
        measured=ratio,
        required=minimum_ratio,
    )


@dataclass(slots=True)
class OpticalSwarmReport:
    findings: list[Finding] = field(default_factory=list)

    def passed(self) -> bool:
        return all(item.passed for item in self.findings)

    def blocking(self) -> list[Finding]:
        return [item for item in self.findings if not item.passed]

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed(),
            "n_checks": len(self.findings),
            "n_blocking": len(self.blocking()),
            "findings": [item.as_dict() for item in self.findings],
        }


def check_optical_swarm(
    channels: list[SpectralChannel],
    *,
    placement_sigma_nm: float = 2.0,
    nominal_separation_nm: float = 5.0,
    forster_nm: float = 5.0,
    required_depth_mm: float = 2.0,
    singlet_oxygen_yield: float = 0.02,
    scaffold: str = "dna",
    photons_before_bleaching: float = 1e6,
    readout_photons_per_sample: float = 1e3,
    samples_required: float = 1e3,
    reconfiguration_s: float = 10.0,
    readout_s: float = 1e-3,
    readout_mode: str = "single_particle",
    ensemble_size: int = 1,
) -> OpticalSwarmReport:
    """Run every gate against one optical swarm design."""

    return OpticalSwarmReport(
        findings=[
            check_spectral_multiplexing(channels),
            check_tissue_penetration(channels, required_depth_mm=required_depth_mm),
            check_scaffold_placement(
                placement_sigma_nm=placement_sigma_nm,
                nominal_separation_nm=nominal_separation_nm,
                forster_nm=forster_nm,
                readout_mode=readout_mode,
                ensemble_size=ensemble_size,
            ),
            check_photodamage(
                singlet_oxygen_yield=singlet_oxygen_yield, scaffold=scaffold
            ),
            check_photon_budget(
                photons_before_bleaching=photons_before_bleaching,
                readout_photons_per_sample=readout_photons_per_sample,
                samples_required=samples_required,
            ),
            check_timescale_separation(
                reconfiguration_s=reconfiguration_s, readout_s=readout_s
            ),
        ]
    )
