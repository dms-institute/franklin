"""What the water itself does to an optical design.

Two facts sit behind every check here, and the second is the one that catches
people out.

**Pure water is extraordinarily transparent in the visible.** Its absorption
minimum sits near 420 nm at under 0.01 per metre — a 1/e depth of order a
hundred metres. Over any laboratory path length, millimetres to centimetres,
water is optically absent.

**Water's window is the inverse of tissue's.** Tissue is opaque in the blue
because of haemoglobin and scattering, and clears into the near-infrared. Water
is clear in the blue and closes progressively through the near-infrared, with
strong vibrational bands past a micron. So the emitter that is optimal in a
cuvette is close to the worst choice in a brain, and vice versa — and a design
that moves from bench to tissue does not merely lose margin, it inverts the
ranking of its candidate emitters.

The third fact is that water's *optical* transparency is not the same as water
being an inert host. Hydroxyl vibrational overtones are efficient acceptors for
near-infrared excited states, so the same solvent that transmits 820 nm light
happily will quench an 820 nm emitter sitting in it. That is a chemical loss,
not an absorption loss, and no amount of path-length shortening fixes it.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .optical import Finding, penetration_depth_mm

#: Pure-water absorption coefficient, 1/m, by wavelength in nm. Literature
#: values (Pope & Fry in the visible, Kou and others through the infrared);
#: scattering is excluded because for pure water it is negligible beside
#: absorption across this range.
WATER_ABSORPTION_PER_M: tuple[tuple[float, float], ...] = (
    (380.0, 0.0115),
    (420.0, 0.0047),
    (450.0, 0.0092),
    (500.0, 0.0257),
    (550.0, 0.0565),
    (600.0, 0.2440),
    (650.0, 0.3500),
    (700.0, 0.6500),
    (750.0, 2.4700),
    (800.0, 2.0700),
    (850.0, 4.3000),
    (900.0, 6.8000),
    (970.0, 44.0000),
    (1050.0, 15.0000),
    (1200.0, 105.0000),
    (1300.0, 130.0000),
    (1450.0, 2900.0000),
)


def water_absorption_per_m(wavelength_nm: float) -> float:
    """Interpolated pure-water absorption. Log-interpolated: the coefficient
    spans six orders of magnitude, and a linear interpolation across a band
    edge would be wrong by orders rather than by percent."""

    points = np.array([row[0] for row in WATER_ABSORPTION_PER_M])
    values = np.log(np.array([row[1] for row in WATER_ABSORPTION_PER_M]))
    return float(np.exp(np.interp(wavelength_nm, points, values)))


def water_penetration_depth_m(wavelength_nm: float) -> float:
    """Depth in pure water at which intensity falls to 1/e."""

    return 1.0 / water_absorption_per_m(wavelength_nm)


def check_water_path(
    *, wavelength_nm: float, path_length_mm: float, max_loss: float = 0.10
) -> Finding:
    """Whether the water between emitter and detector matters at all.

    For nearly every in-vitro geometry the answer is no, and the check exists
    to say so with a number rather than to leave it as an assumption.
    """

    depth_m = water_penetration_depth_m(wavelength_nm)
    loss = 1.0 - float(np.exp(-(path_length_mm * 1e-3) / depth_m))
    passed = loss <= max_loss
    return Finding(
        check="water_path_absorption",
        passed=passed,
        detail=(
            f"{wavelength_nm:.0f} nm through {path_length_mm:.1f} mm of water "
            f"loses {loss * 100:.2f}% (1/e depth {depth_m:.3g} m)"
            + (
                "; move to the visible, where water's absorption minimum sits"
                if not passed
                else ""
            )
        ),
        measured=round(loss, 5),
        required=max_loss,
    )


def check_oh_quenching(
    *, wavelength_nm: float, deuterated: bool = False, encapsulated: bool = False
) -> Finding:
    """Whether the solvent will quench the emitter non-radiatively.

    Hydroxyl stretch overtones accept energy efficiently from excited states in
    the near-infrared. The effect grows as emission moves red, because fewer
    vibrational quanta are needed to bridge the gap, and it is the reason
    near-infrared emitters in ordinary water routinely under-perform their
    quoted quantum yields.

    Deuteration or a rigid shell both suppress it — the first by moving the
    oscillator frequency, the second by removing the solvent from contact.
    """

    if wavelength_nm < 650.0:
        severity = 0.0
        note = "visible emission; OH overtones are too far off-resonance to accept"
    else:
        # Roughly one order of magnitude per few hundred nm into the infrared.
        severity = min(1.0, (wavelength_nm - 650.0) / 700.0)
        note = (
            f"near-infrared emission at {wavelength_nm:.0f} nm couples to OH "
            "overtones"
        )
    if deuterated:
        severity *= 0.1
        note += "; D2O suppresses this roughly tenfold"
    if encapsulated:
        severity *= 0.2
        note += "; a rigid shell removes the solvent from contact"

    passed = severity <= 0.25
    return Finding(
        check="oh_quenching",
        passed=passed,
        detail=(
            note
            + f" -- estimated non-radiative severity {severity:.2f}"
            + (
                "; expect the measured quantum yield to fall well below the "
                "quoted figure unless the emitter is shelled or the solvent "
                "deuterated"
                if not passed
                else ""
            )
        ),
        measured=round(severity, 3),
        required=0.25,
    )


def check_oxygen_quenching(
    *, dissolved_oxygen: bool = True, triplet_lifetime_us: float = 1.0
) -> Finding:
    """Dissolved oxygen: quenches emission, bleaches the emitter, makes ROS.

    Air-saturated water holds enough oxygen to quench any long-lived excited
    state, and the product is singlet oxygen — which is the same species the
    photodamage gate worries about on a DNA scaffold. Degassing or an oxygen
    scavenger addresses all three at once, which is why they are one check.
    """

    if not dissolved_oxygen:
        return Finding(
            check="oxygen_quenching",
            passed=True,
            detail="degassed or scavenged; triplet quenching and ROS suppressed",
            measured=0.0,
        )
    # Diffusion-limited quenching at ~2e-4 M O2 in air-saturated water.
    rate_per_s = 1.5e9 * 2.0e-4
    quenched_fraction = 1.0 / (1.0 + 1.0 / (rate_per_s * triplet_lifetime_us * 1e-6))
    passed = quenched_fraction <= 0.5
    return Finding(
        check="oxygen_quenching",
        passed=passed,
        detail=(
            f"air-saturated water quenches ~{quenched_fraction * 100:.0f}% of a "
            f"{triplet_lifetime_us:.1f} us triplet population, bleaching the "
            "emitter and generating singlet oxygen"
            + (
                "; degas or add a scavenger, or use an emitter with no long-lived "
                "triplet"
                if not passed
                else ""
            )
        ),
        measured=round(quenched_fraction, 4),
        required=0.5,
    )


def window_comparison(wavelengths_nm: tuple[float, ...] = (450.0, 550.0, 640.0, 820.0, 1300.0)) -> list[dict[str, Any]]:
    """Water depth against tissue depth, band by band.

    The table that shows the two media want opposite emitters.
    """

    rows = []
    for wavelength in wavelengths_nm:
        water_m = water_penetration_depth_m(wavelength)
        tissue_mm = penetration_depth_mm(wavelength)
        rows.append(
            {
                "wavelength_nm": wavelength,
                "water_depth_m": round(water_m, 4),
                "tissue_depth_mm": round(tissue_mm, 4),
                "ratio_water_over_tissue": round(water_m / (tissue_mm * 1e-3), 1),
            }
        )
    return rows
