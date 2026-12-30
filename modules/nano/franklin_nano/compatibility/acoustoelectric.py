"""Acoustoelectric sensing: ultrasound as a spatial encoder for electrical activity.

The acoustoelectric effect is a pressure dependence of conductivity,
``sigma(P) = sigma_0 (1 + K P)``. Focus ultrasound into a voxel and only that
voxel's conductivity is modulated, so the component of the surface signal at the
ultrasound modulation frequency originates *only* from the focus. Location is
encoded by the insonation rather than inferred, which sidesteps the ill-posed
inverse problem that limits surface electrical recording.

Holographic drive extends this: a phased array can synthesise several foci at
once, each with its own modulation code, so voxels are read in parallel rather
than scanned one at a time.

Why this module exists alongside the optical ones: ultrasound is not
depth-limited the way light is. The optical checks put a hard ~1 mm ceiling on
any in-vivo photonic scheme. Ultrasound reaches the whole brain, so the
constraint moves from *depth* to *signal amplitude* — and amplitude is a
quantity a contrast agent can change, which depth was not.

Everything here is order-of-magnitude. ``K`` is measured, the pressures and
skull transmission are literature-typical, and the neural source amplitude is
the loosest number in the calculation by some margin. Treat the outputs as a
feasibility envelope, not a specification.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .optical import Finding

#: Acoustoelectric interaction constant for physiological saline, per Pa.
#: Roughly 0.034 %/MPa, i.e. 3.4e-4 fractional change per MPa.
K_SALINE_PER_PA = 3.4e-10

#: Mechanical index ceiling for diagnostic exposure. MI = P_neg(MPa)/sqrt(f_MHz).
MECHANICAL_INDEX_LIMIT = 1.9

#: Skull pressure transmission, by frequency in MHz. Falls steeply: the reason
#: transcranial work lives below about 1 MHz, and the reason spatial resolution
#: is capped at a millimetre or two.
SKULL_TRANSMISSION: tuple[tuple[float, float], ...] = (
    (0.25, 0.45),
    (0.50, 0.30),
    (1.00, 0.15),
    (2.00, 0.04),
    (5.00, 0.005),
)


def skull_transmission(frequency_mhz: float) -> float:
    """Fraction of pressure amplitude surviving the skull."""

    points = [row[0] for row in SKULL_TRANSMISSION]
    values = [math.log(row[1]) for row in SKULL_TRANSMISSION]
    if frequency_mhz <= points[0]:
        return math.exp(values[0])
    if frequency_mhz >= points[-1]:
        return math.exp(values[-1])
    for index in range(len(points) - 1):
        if points[index] <= frequency_mhz <= points[index + 1]:
            span = points[index + 1] - points[index]
            weight = (frequency_mhz - points[index]) / span
            return math.exp(values[index] * (1 - weight) + values[index + 1] * weight)
    return math.exp(values[-1])


def focal_diameter_mm(frequency_mhz: float, f_number: float = 1.0) -> float:
    """Lateral focal width, roughly ``f_number * wavelength``.

    Speed of sound in brain is about 1540 m/s, so the wavelength at 0.5 MHz is
    ~3 mm. This is the resolution ceiling, and it is set by the same frequency
    the skull forces downward — the two constraints pull against each other.
    """

    wavelength_mm = 1.54 / frequency_mhz
    return f_number * wavelength_mm


def mechanical_index(pressure_mpa: float, frequency_mhz: float) -> float:
    return pressure_mpa / math.sqrt(frequency_mhz)


#: Largest strain for which the linear elastic and linear-tunnelling forms hold.
#: Above this the network is being crushed, not modulated.
MAX_LINEAR_STRAIN = 0.01


def tunnelling_ae_constant(
    *,
    tunnel_decay_nm: float = 1.0,
    particle_spacing_nm: float = 10.0,
    matrix_modulus_pa: float = 1.0e9,
    pressure_pa: float | None = None,
) -> float:
    """Acoustoelectric constant of a tunnelling particle network, per Pa.

    A conductance of the form ``g ~ exp(-d / lambda)`` responds to strain as
    ``dg/g = -(d/lambda) * epsilon``, so a network whose conduction is
    tunnelling-dominated is far more pressure-sensitive than an ionic medium.

    This is the same extreme distance sensitivity that made a DNA-templated
    conductive circuit impossible — placement error of 2 nm spread conductance
    over seventeen orders of magnitude. Here that sensitivity is the *signal*.
    The physics is identical; only whether it helps or hurts has changed, which
    is a reasonable argument for keeping both checks in one toolkit.
    """

    strain_per_pa = 1.0 / matrix_modulus_pa
    if pressure_pa is not None:
        strain = pressure_pa * strain_per_pa
        if strain > MAX_LINEAR_STRAIN:
            # Refuse rather than extrapolate. A soft matrix looks spectacular in
            # this formula precisely because it is being deformed enormously:
            # at 0.6 MPa into a 1 MPa gel the implied strain is 0.6, which is
            # not a modulated network but a destroyed one. The linear form
            # returns its largest numbers exactly where it is least valid,
            # which is the most dangerous shape an approximation can have.
            raise ValueError(
                f"implied strain {strain:.3f} exceeds the {MAX_LINEAR_STRAIN} "
                "linear limit; a matrix this soft is crushed rather than "
                f"modulated at {pressure_pa / 1e6:.2f} MPa. Need a modulus above "
                f"{pressure_pa / MAX_LINEAR_STRAIN / 1e6:.0f} MPa"
            )
    return (particle_spacing_nm / tunnel_decay_nm) * strain_per_pa


def minimum_matrix_modulus_pa(pressure_pa: float) -> float:
    """Softest matrix that still responds linearly at this pressure."""

    return pressure_pa / MAX_LINEAR_STRAIN


@dataclass(slots=True)
class AcoustoelectricEstimate:
    frequency_mhz: float
    pressure_in_situ_mpa: float
    mechanical_index: float
    focal_diameter_mm: float
    focal_volume_mm3: float
    interaction_constant_per_pa: float
    modulation_depth: float
    signal_v: float
    noise_v: float
    averages_for_snr1: float
    seconds_per_voxel: float
    parallel_foci: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "frequency_mhz": self.frequency_mhz,
            "pressure_in_situ_mpa": round(self.pressure_in_situ_mpa, 4),
            "mechanical_index": round(self.mechanical_index, 3),
            "focal_diameter_mm": round(self.focal_diameter_mm, 3),
            "focal_volume_mm3": round(self.focal_volume_mm3, 4),
            "interaction_constant_per_pa": self.interaction_constant_per_pa,
            "modulation_depth": self.modulation_depth,
            "signal_v": self.signal_v,
            "noise_v_per_rthz": self.noise_v,
            "averages_for_snr1": round(self.averages_for_snr1, 1),
            "seconds_per_voxel": round(self.seconds_per_voxel, 3),
            "parallel_foci": self.parallel_foci,
        }


def estimate(
    *,
    frequency_mhz: float = 0.5,
    surface_pressure_mpa: float = 2.0,
    focal_source_v: float = 1.0e-6,
    interaction_constant_per_pa: float = K_SALINE_PER_PA,
    noise_v_per_rthz: float = 3.0e-7,
    modulation_bandwidth_hz: float = 1000.0,
    parallel_foci: int = 1,
    power_limited: bool = True,
) -> AcoustoelectricEstimate:
    """Signal, noise and dwell time for one acoustoelectric voxel.

    ``focal_source_v`` is the surface potential contributed by the focal volume
    alone — not total scalp EEG, which sums a large synchronised area. It is by
    far the least certain input here.
    """

    transmission = skull_transmission(frequency_mhz)
    in_situ = surface_pressure_mpa * transmission

    # Power splitting. An array with a fixed acoustic power budget that forms N
    # simultaneous foci gives each of them P_total/N, so pressure per focus
    # falls as 1/sqrt(N).
    #
    # This cancels the parallelism exactly, and the cancellation is worth
    # spelling out because it is invisible until written down. Signal scales
    # with pressure, so signal_N = signal_1 / sqrt(N). Averages needed scale as
    # 1/signal^2, hence N times more per focus. Measuring N voxels at once
    # therefore takes N times longer per voxel, and N voxels in that time — the
    # same total as scanning them one by one.
    #
    # Holography still buys simultaneity, no mechanical scanning, and the
    # ability to correlate voxels. It does not buy throughput under a fixed
    # power budget, and an earlier version of this model claimed a 1024-fold
    # speed-up that does not exist.
    if power_limited and parallel_foci > 1:
        in_situ = in_situ / math.sqrt(parallel_foci)

    modulation = interaction_constant_per_pa * in_situ * 1.0e6
    signal = modulation * focal_source_v
    # Coherent averaging: SNR grows as sqrt(N).
    noise_in_band = noise_v_per_rthz * math.sqrt(modulation_bandwidth_hz)
    averages = (noise_in_band / signal) ** 2 if signal > 0 else math.inf
    dwell = averages / modulation_bandwidth_hz / max(parallel_foci, 1)
    diameter = focal_diameter_mm(frequency_mhz)
    return AcoustoelectricEstimate(
        frequency_mhz=frequency_mhz,
        pressure_in_situ_mpa=in_situ,
        mechanical_index=mechanical_index(in_situ, frequency_mhz),
        focal_diameter_mm=diameter,
        focal_volume_mm3=(math.pi / 6.0) * diameter**3,
        interaction_constant_per_pa=interaction_constant_per_pa,
        modulation_depth=modulation,
        signal_v=signal,
        noise_v=noise_v_per_rthz,
        averages_for_snr1=averages,
        seconds_per_voxel=dwell,
        parallel_foci=parallel_foci,
    )


def check_safety(est: AcoustoelectricEstimate) -> Finding:
    passed = est.mechanical_index <= MECHANICAL_INDEX_LIMIT
    return Finding(
        check="acoustic_safety",
        passed=passed,
        detail=(
            f"in-situ {est.pressure_in_situ_mpa:.2f} MPa at "
            f"{est.frequency_mhz:.2f} MHz gives MI {est.mechanical_index:.2f}"
            + ("" if passed else f"; above the {MECHANICAL_INDEX_LIMIT} limit")
        ),
        measured=round(est.mechanical_index, 3),
        required=MECHANICAL_INDEX_LIMIT,
    )


def check_frame_rate(
    est: AcoustoelectricEstimate,
    *,
    voxels: int = 1000,
    required_frame_s: float = 1.0,
) -> Finding:
    """Whether a useful volume can be read fast enough to track anything.

    The gate that decides between an imaging technique and a brain-computer
    interface. Neural events live on tens of milliseconds; a scheme needing
    minutes per voxel is a research instrument, not an interface.
    """

    frame = est.seconds_per_voxel * voxels
    passed = frame <= required_frame_s
    return Finding(
        check="frame_rate",
        passed=passed,
        detail=(
            f"{est.seconds_per_voxel:.3g} s per voxel x {voxels} voxels "
            f"= {frame:.3g} s per frame "
            f"({est.parallel_foci} focus/foci in parallel)"
            + (
                f"; {frame / required_frame_s:.0f}x too slow for a "
                f"{required_frame_s:.1f} s frame"
                if not passed
                else ""
            )
        ),
        measured=float(f"{frame:.4g}"),
        required=required_frame_s,
    )


#: FDA spatial-peak temporal-average intensity limit for cranial exposure,
#: W/cm^2. The constraint that decides how much of the time the interrogating
#: beam may be on at all.
ISPTA_LIMIT_W_CM2 = 0.72

#: Density and sound speed of brain, for the intensity conversion.
RHO_C = 1000.0 * 1540.0


def focal_intensity_w_cm2(pressure_mpa: float) -> float:
    """Spatial-peak intensity at a focus, W/cm^2."""

    pressure_pa = pressure_mpa * 1e6
    return (pressure_pa**2 / (2.0 * RHO_C)) * 1e-4


def check_thermal_budget(est: AcoustoelectricEstimate) -> Finding:
    """Duty cycle the exposure limit allows, and what it costs in frame time.

    The other half of acoustic safety, and the one that binds when an array is
    *not* power-limited: mechanical index governs a single pulse, but ISPTA
    governs the time average, so a continuously interrogating beam is capped
    long before its peak pressure is.
    """

    intensity = focal_intensity_w_cm2(est.pressure_in_situ_mpa)
    duty = min(1.0, ISPTA_LIMIT_W_CM2 / intensity) if intensity > 0 else 1.0
    penalty = 1.0 / duty
    passed = duty >= 0.5
    return Finding(
        check="thermal_budget",
        passed=passed,
        detail=(
            f"focal intensity {intensity:.1f} W/cm2 against a "
            f"{ISPTA_LIMIT_W_CM2} W/cm2 ISPTA limit allows a {duty * 100:.1f}% "
            f"duty cycle, stretching every measurement by {penalty:.0f}x"
            + (
                "; the beam cannot stay on long enough to average"
                if not passed
                else ""
            )
        ),
        measured=round(duty, 5),
        required=0.5,
    )


def check_resolution(
    est: AcoustoelectricEstimate, *, required_mm: float = 3.0
) -> Finding:
    passed = est.focal_diameter_mm <= required_mm
    return Finding(
        check="spatial_resolution",
        passed=passed,
        detail=(
            f"{est.focal_diameter_mm:.2f} mm focus at {est.frequency_mhz:.2f} MHz"
            + (
                "; raising frequency sharpens the focus but the skull attenuates "
                "it faster than the resolution improves"
                if not passed
                else ""
            )
        ),
        measured=round(est.focal_diameter_mm, 3),
        required=required_mm,
    )
