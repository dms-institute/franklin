"""Optical coupling: energy transfer, emission, and what limits a photonic swarm.

The transduction layer for a system built from emitters and sensors rather than
conductors. Two mechanisms matter and they have very different reach:

* **FRET** — dipole-dipole energy transfer, efficiency ``1/(1 + (r/R0)^6)``,
  with ``R0`` typically 3-6 nm. Distance-sensitive enough to be a molecular
  ruler, forgiving enough to survive real placement error.
* **Electron transfer** — Marcus rate, exponential in donor-acceptor
  separation, decay constant of order 10 per nm through an organic or aqueous
  gap.

The difference between those two exponents is the single most important number
when choosing an architecture. Over a 3 to 7 nm span FRET efficiency moves less
than one order of magnitude; tunnelling moves about forty. A scaffold that
places components to +/-2 nm is a precision instrument for the first and
useless for the second, and no amount of fabrication care changes that — the
sensitivity of the mechanism exceeds the precision of the scaffold by more than
ten decades.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

#: Reduced Planck constant, eV.s. Boltzmann constant, eV/K.
HBAR_EV_S = 6.582119569e-16
K_B_EV = 8.617333262e-5

#: Tunnelling decay constant through an organic or aqueous gap, per nm.
#: Used only for the comparison against FRET; a designed tunnel junction would
#: measure its own.
BETA_PER_NM = 10.0


def forster_radius_nm(
    *,
    quantum_yield: float,
    overlap_integral_m1cm1nm4: float,
    refractive_index: float = 1.33,
    orientation_factor: float = 2.0 / 3.0,
) -> float:
    """Foerster radius from spectral overlap.

    ``R0^6 = 8.79e-5 * kappa^2 * n^-4 * Q_D * J`` with ``R0`` in nm when the
    overlap integral is in M^-1 cm^-1 nm^4.

    The orientation factor defaults to 2/3, the isotropic average. That is the
    right default for freely rotating dyes and the wrong one for a dye held
    rigidly on a scaffold — which is most of the point of using a scaffold. A
    design that fixes orientation should say so, because kappa^2 ranges from 0
    to 4 and can move R0 by a factor of 1.35 either way.
    """

    if not (0.0 < quantum_yield <= 1.0):
        raise ValueError(f"quantum yield must be in (0, 1]; got {quantum_yield}")
    r6 = (
        8.79e-5
        * orientation_factor
        * quantum_yield
        * overlap_integral_m1cm1nm4
        / refractive_index**4
    )
    return float(r6 ** (1.0 / 6.0))


def fret_efficiency(separation_nm: float | np.ndarray, forster_nm: float) -> Any:
    """Energy-transfer efficiency at a given donor-acceptor separation."""

    separation = np.asarray(separation_nm, dtype=float)
    return 1.0 / (1.0 + (separation / forster_nm) ** 6)


def tunnelling_conductance(separation_nm: float | np.ndarray) -> Any:
    """Relative conductance across a gap, for comparison with FRET."""

    return np.exp(-BETA_PER_NM * np.asarray(separation_nm, dtype=float))


@dataclass(slots=True)
class PlacementTolerance:
    """How much a scaffold's positional error costs each mechanism.

    The comparison this module exists to make. Reports the spread in the
    coupling produced by a given placement uncertainty, for FRET and for
    tunnelling, in orders of magnitude.
    """

    placement_sigma_nm: float
    nominal_separation_nm: float
    forster_nm: float
    fret_decades: float
    tunnelling_decades: float
    fret_mean_efficiency: float

    #: "single_particle" reads each emitter on its own, so every particle's
    #: placement error lands directly in its reported value. "ensemble" reads
    #: many at once, and the spread averages down as 1/sqrt(N) — which is the
    #: entire reason a swarm can tolerate a scaffold a single device could not.
    readout_mode: str = "single_particle"
    ensemble_size: int = 1

    def effective_decades(self) -> float:
        if self.readout_mode == "ensemble" and self.ensemble_size > 1:
            return self.fret_decades / math.sqrt(self.ensemble_size)
        return self.fret_decades

    def verdict(self) -> tuple[bool, str]:
        effective = self.effective_decades()
        if effective > 1.0:
            # Advice depends on the pair's role, and getting this backwards is
            # easy: FRET is *steepest* at r = R0, which is what makes it a
            # ruler. The flat regions are well inside and well outside R0. So
            # "move nearer R0" is the right instruction for a sensor and
            # exactly the wrong one for a relay.
            return False, (
                f"placement sigma {self.placement_sigma_nm:.1f} nm spreads FRET "
                f"efficiency over {effective:.1f} decades at a "
                f"{self.nominal_separation_nm:.1f} nm separation against "
                f"R0 = {self.forster_nm:.1f} nm. As a relay, move well inside R0 "
                f"(~{0.5 * self.forster_nm:.1f} nm) where the curve is flat. As a "
                "sensor this spread IS the noise floor, so it needs ratiometric "
                "or lifetime readout, tighter attachment, or ensemble averaging"
            )
        return True, (
            f"FRET holds to {effective:.2f} decades under "
            f"{self.placement_sigma_nm:.1f} nm placement error "
            f"(mean efficiency {self.fret_mean_efficiency:.2f}"
            + (
                f", averaged over {self.ensemble_size} particles"
                if self.readout_mode == "ensemble" and self.ensemble_size > 1
                else ""
            )
            + f"); the same error would spread a tunnelling coupling over "
            f"{self.tunnelling_decades:.0f} decades"
        )

    def as_dict(self) -> dict[str, Any]:
        ok, reason = self.verdict()
        return {
            "placement_sigma_nm": self.placement_sigma_nm,
            "nominal_separation_nm": self.nominal_separation_nm,
            "forster_radius_nm": self.forster_nm,
            "readout_mode": self.readout_mode,
            "ensemble_size": self.ensemble_size,
            "fret_spread_decades": round(self.fret_decades, 3),
            "effective_spread_decades": round(self.effective_decades(), 3),
            "tunnelling_spread_decades": round(self.tunnelling_decades, 1),
            "fret_mean_efficiency": round(self.fret_mean_efficiency, 4),
            "mechanism_ratio": round(
                self.tunnelling_decades / max(self.fret_decades, 1e-9), 1
            ),
            "tolerable": ok,
            "verdict": reason,
        }


def placement_tolerance(
    *,
    placement_sigma_nm: float,
    nominal_separation_nm: float,
    forster_nm: float = 5.0,
    readout_mode: str = "single_particle",
    ensemble_size: int = 1,
    samples: int = 20000,
    seed: int = 0,
) -> PlacementTolerance:
    """Propagate scaffold placement error into optical and electrical coupling."""

    if readout_mode not in {"single_particle", "ensemble"}:
        raise ValueError(
            f"readout_mode must be 'single_particle' or 'ensemble'; got {readout_mode!r}"
        )
    rng = np.random.default_rng(seed)
    separations = np.clip(
        rng.normal(nominal_separation_nm, placement_sigma_nm, samples), 0.3, None
    )

    def decades(values: np.ndarray) -> float:
        low, high = np.quantile(values, [0.05, 0.95])
        if low <= 0.0:
            return math.inf
        return float(math.log10(high / low))

    efficiency = fret_efficiency(separations, forster_nm)
    conductance = tunnelling_conductance(separations)
    return PlacementTolerance(
        placement_sigma_nm=placement_sigma_nm,
        nominal_separation_nm=nominal_separation_nm,
        forster_nm=forster_nm,
        fret_decades=decades(efficiency),
        tunnelling_decades=decades(conductance),
        fret_mean_efficiency=float(efficiency.mean()),
        readout_mode=readout_mode,
        ensemble_size=ensemble_size,
    )


def marcus_rate_per_s(
    *,
    coupling_ev: float,
    reorganisation_ev: float,
    driving_force_ev: float,
    temperature_k: float = 310.0,
) -> float:
    """Non-adiabatic electron-transfer rate.

    ``k = (2 pi / hbar) |H|^2 (4 pi lambda kT)^-1/2 exp(-(dG + lambda)^2 / 4 lambda kT)``

    Retained because carbon dots are studied as photoinduced electron donors
    and acceptors, so a sensing scheme may deliberately use transfer rather
    than energy transfer. Note the inverted region: making the reaction more
    favourable slows it once ``-dG`` exceeds ``lambda``.
    """

    if reorganisation_ev <= 0.0:
        raise ValueError("reorganisation energy must be positive")
    kt = K_B_EV * temperature_k
    prefactor = (2.0 * math.pi / HBAR_EV_S) * coupling_ev**2
    normalisation = 1.0 / math.sqrt(4.0 * math.pi * reorganisation_ev * kt)
    exponent = -((driving_force_ev + reorganisation_ev) ** 2) / (
        4.0 * reorganisation_ev * kt
    )
    return float(prefactor * normalisation * math.exp(exponent))


@dataclass(slots=True)
class SpectralChannel:
    """One addressable optical channel."""

    name: str
    excitation_nm: float
    emission_nm: float
    fwhm_nm: float
    quantum_yield: float
    lifetime_ns: float = 5.0

    def overlaps(self, other: "SpectralChannel") -> float:
        """Fractional overlap of two Gaussian emission bands."""

        s1 = self.fwhm_nm / 2.3548
        s2 = other.fwhm_nm / 2.3548
        gap = abs(self.emission_nm - other.emission_nm)
        # Bhattacharyya coefficient for two Gaussians: 1 is identical, 0 disjoint.
        variance = s1**2 + s2**2
        return float(
            math.sqrt(2.0 * s1 * s2 / variance) * math.exp(-(gap**2) / (4.0 * variance))
        )
