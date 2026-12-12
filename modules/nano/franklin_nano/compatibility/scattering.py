"""Turbidity: the swarm getting in its own way.

The gap flagged when the medium checks were written. Water is transparent, but
a suspension of particles is not, and the particles doing the scattering are
the same ones doing the sensing. At high loading a swarm dims its own readout.

Rayleigh scattering applies while the particle is well below the wavelength,
which covers carbon dots comfortably and nano-onions marginally. Written in
terms of volume fraction, the turbidity of a monodisperse suspension is

    tau = phi * d^3 * (4 pi^4 / lambda^4) * ((m^2-1)/(m^2+2))^2

with ``m`` the particle-to-medium refractive index ratio. Two consequences fall
straight out of that form and both matter for design:

* **Cubic in diameter at fixed volume fraction.** Splitting the same material
  into smaller particles reduces scattering sharply. A 30 nm nano-onion
  scatters 216 times as much as a 5 nm dot at equal loading.
* **Inverse fourth power in wavelength.** Scattering pushes *against* the blue
  preference that water transparency argues for. The two constraints pull in
  opposite directions, and which one wins depends entirely on loading.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .optical import Finding

#: Above this ratio of diameter to wavelength the Rayleigh form understates
#: scattering and a Mie treatment is required. Reported rather than silently
#: extrapolated.
RAYLEIGH_VALIDITY = 0.1


def turbidity_per_m(
    *,
    volume_fraction: float,
    diameter_nm: float,
    wavelength_nm: float,
    particle_index: float = 1.6,
    medium_index: float = 1.33,
) -> float:
    """Rayleigh turbidity of a monodisperse suspension, 1/m."""

    if volume_fraction <= 0.0:
        return 0.0
    m = particle_index / medium_index
    contrast = ((m**2 - 1.0) / (m**2 + 2.0)) ** 2
    diameter_m = diameter_nm * 1e-9
    # Wavelength inside the medium.
    wavelength_m = (wavelength_nm * 1e-9) / medium_index
    return float(
        volume_fraction
        * diameter_m**3
        * (4.0 * math.pi**4 / wavelength_m**4)
        * contrast
    )


def rayleigh_valid(diameter_nm: float, wavelength_nm: float) -> bool:
    return (diameter_nm / wavelength_nm) <= RAYLEIGH_VALIDITY


def check_turbidity(
    *,
    volume_fraction: float,
    diameter_nm: float,
    wavelength_nm: float,
    path_length_mm: float,
    particle_index: float = 1.6,
    max_loss: float = 0.10,
) -> Finding:
    """Whether the swarm is optically thin over the read-out path."""

    tau = turbidity_per_m(
        volume_fraction=volume_fraction,
        diameter_nm=diameter_nm,
        wavelength_nm=wavelength_nm,
        particle_index=particle_index,
    )
    loss = 1.0 - math.exp(-tau * path_length_mm * 1e-3)
    passed = loss <= max_loss
    caveat = (
        ""
        if rayleigh_valid(diameter_nm, wavelength_nm)
        else (
            f"; d/lambda = {diameter_nm / wavelength_nm:.2f} exceeds the Rayleigh "
            "validity limit, so this understates the true scattering and needs a "
            "Mie calculation"
        )
    )
    return Finding(
        check="swarm_turbidity",
        passed=passed,
        detail=(
            f"{diameter_nm:.0f} nm particles at phi={volume_fraction:.1e} scatter "
            f"{loss * 100:.2f}% over {path_length_mm:.1f} mm at {wavelength_nm:.0f} nm "
            f"(tau = {tau:.3g} /m)"
            + caveat
            + (
                "; reduce loading, use smaller particles, or move red where "
                "1/lambda^4 helps"
                if not passed
                else ""
            )
        ),
        measured=round(loss, 5),
        required=max_loss,
    )


def loading_ceiling(
    *,
    diameter_nm: float,
    wavelength_nm: float,
    path_length_mm: float,
    max_loss: float = 0.10,
    particle_index: float = 1.6,
) -> float:
    """Highest volume fraction that stays optically thin.

    The number a swarm design actually needs: how many particles it may deploy
    before they start hiding one another.
    """

    unit = turbidity_per_m(
        volume_fraction=1.0,
        diameter_nm=diameter_nm,
        wavelength_nm=wavelength_nm,
        particle_index=particle_index,
    )
    if unit <= 0.0:
        return 1.0
    tau_max = -math.log(1.0 - max_loss) / (path_length_mm * 1e-3)
    return float(min(1.0, tau_max / unit))


def particles_per_ml(volume_fraction: float, diameter_nm: float) -> float:
    """Particle count per millilitre at a given loading."""

    particle_volume_m3 = (math.pi / 6.0) * (diameter_nm * 1e-9) ** 3
    return float(volume_fraction * 1e-6 / particle_volume_m3)


def sweep(
    diameters_nm: tuple[float, ...] = (5.0, 10.0, 30.0),
    wavelengths_nm: tuple[float, ...] = (450.0, 640.0, 820.0),
    *,
    path_length_mm: float = 10.0,
) -> list[dict[str, Any]]:
    """Loading ceiling across particle sizes and bands."""

    rows = []
    for diameter in diameters_nm:
        for wavelength in wavelengths_nm:
            ceiling = loading_ceiling(
                diameter_nm=diameter,
                wavelength_nm=wavelength,
                path_length_mm=path_length_mm,
            )
            rows.append(
                {
                    "diameter_nm": diameter,
                    "wavelength_nm": wavelength,
                    "max_volume_fraction": float(f"{ceiling:.3g}"),
                    "particles_per_ml": float(
                        f"{particles_per_ml(ceiling, diameter):.3g}"
                    ),
                    "rayleigh_valid": rayleigh_valid(diameter, wavelength),
                }
            )
    return rows
