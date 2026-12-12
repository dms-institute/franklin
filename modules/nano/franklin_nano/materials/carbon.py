"""Carbon dots and carbon nano-onions as declared optical components.

Values are literature-typical rather than supplier-specific, because carbon dot
photophysics depends strongly on synthesis route and there is no single
datasheet to transcribe. They carry ``literature`` provenance with the
synthesis family named in the source, and the ranges are wide on purpose: a
design whose viability turns on the difference between a 0.10 and a 0.20
quantum yield is a design that needs its own characterisation, and the honest
way to say so is to make the uncertainty visible rather than to pick a number.

The important, awkward fact encoded here: most carbon dots emit blue-green.
That is the property that decides whether an in-vivo optical swarm is possible
at all, and it is why the near-infrared entries carry the caveats they do.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..core.provenance import Quantity, literature
from ..simulation.photophysics.transfer import SpectralChannel


@dataclass(slots=True)
class OpticalComponent:
    """An emitter or absorber with its photophysics."""

    name: str
    family: str
    diameter_nm: Quantity
    excitation_nm: float
    emission_nm: float
    fwhm_nm: float
    quantum_yield: Quantity
    lifetime_ns: Quantity
    singlet_oxygen_yield: Quantity
    photons_before_bleaching: Quantity
    notes: str = ""

    def channel(self) -> SpectralChannel:
        return SpectralChannel(
            name=self.name,
            excitation_nm=self.excitation_nm,
            emission_nm=self.emission_nm,
            fwhm_nm=self.fwhm_nm,
            quantum_yield=float(self.quantum_yield.value),
            lifetime_ns=float(self.lifetime_ns.value),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "family": self.family,
            "diameter_nm": self.diameter_nm.as_dict(),
            "excitation_nm": self.excitation_nm,
            "emission_nm": self.emission_nm,
            "fwhm_nm": self.fwhm_nm,
            "quantum_yield": self.quantum_yield.as_dict(),
            "lifetime_ns": self.lifetime_ns.as_dict(),
            "singlet_oxygen_yield": self.singlet_oxygen_yield.as_dict(),
            "photons_before_bleaching": self.photons_before_bleaching.as_dict(),
            "notes": self.notes,
        }


def _q(value: float, unit: str, source: str, sigma: float) -> Quantity:
    return literature(value, unit, source=source, sigma=sigma)


#: Blue-green carbon dot: the common case, and the one that cannot be read at
#: depth. Included so a design that reaches for "a carbon dot" gets told.
CITRIC_ACID_CD = OpticalComponent(
    name="CD-blue",
    family="carbon_dot",
    diameter_nm=_q(3.5, "nm", "citric acid / ethylenediamine hydrothermal CDs", 1.0),
    excitation_nm=360.0,
    emission_nm=450.0,
    fwhm_nm=90.0,
    quantum_yield=_q(0.45, "dimensionless", "citric acid CDs, typical", 0.15),
    lifetime_ns=_q(8.0, "ns", "citric acid CDs, typical", 3.0),
    singlet_oxygen_yield=_q(0.02, "dimensionless", "unmodified CDs, low", 0.02),
    photons_before_bleaching=_q(1.0e7, "photons", "CDs are notably photostable", 5e6),
    notes="Blue emission. Attenuated by roughly 8 /mm in tissue; unusable at depth.",
)

#: Red-shifted carbon dot. Harder to make, lower yield, and the honest entry
#: for anyone who needs light to travel.
RED_SHIFTED_CD = OpticalComponent(
    name="CD-red",
    family="carbon_dot",
    diameter_nm=_q(6.0, "nm", "solvothermal red-emissive CDs", 2.0),
    excitation_nm=560.0,
    emission_nm=640.0,
    fwhm_nm=100.0,
    quantum_yield=_q(0.15, "dimensionless", "red-emissive CDs, typical", 0.08),
    lifetime_ns=_q(5.0, "ns", "red-emissive CDs", 2.0),
    singlet_oxygen_yield=_q(0.08, "dimensionless", "red CDs generate more ROS", 0.05),
    photons_before_bleaching=_q(3.0e6, "photons", "less stable than blue CDs", 2e6),
    notes=(
        "Red emission penetrates further but quantum yield drops and singlet "
        "oxygen rises, which matters on an oxidisable scaffold."
    ),
)

#: Near-infrared carbon dot. The entry that makes an in-vivo swarm arguable.
NIR_CD = OpticalComponent(
    name="CD-nir",
    family="carbon_dot",
    diameter_nm=_q(8.0, "nm", "NIR-emissive CDs, reported", 3.0),
    excitation_nm=720.0,
    emission_nm=820.0,
    fwhm_nm=120.0,
    quantum_yield=_q(0.06, "dimensionless", "NIR CDs, reported range is wide", 0.05),
    lifetime_ns=_q(4.0, "ns", "NIR CDs", 2.0),
    singlet_oxygen_yield=_q(0.05, "dimensionless", "varies with surface state", 0.04),
    photons_before_bleaching=_q(2.0e6, "photons", "estimated from red CDs", 1.5e6),
    notes=(
        "Sits in the NIR-I window. Quantum yield is low and reported values "
        "vary by an order of magnitude between syntheses; characterise before "
        "designing against this row."
    ),
)

#: Carbon nano-onion. Broadly absorbing, weakly emissive when functionalised.
#: Its useful role in an optical system is as a quencher or antenna, not as an
#: addressable emitter.
CARBON_NANO_ONION = OpticalComponent(
    name="CNO",
    family="carbon_nano_onion",
    diameter_nm=_q(30.0, "nm", "annealed nanodiamond-derived CNOs", 15.0),
    excitation_nm=400.0,
    emission_nm=520.0,
    fwhm_nm=140.0,
    quantum_yield=_q(0.03, "dimensionless", "functionalised CNOs, weak", 0.02),
    lifetime_ns=_q(3.0, "ns", "functionalised CNOs", 1.5),
    singlet_oxygen_yield=_q(0.01, "dimensionless", "low", 0.01),
    photons_before_bleaching=_q(1.0e7, "photons", "carbon frameworks are robust", 5e6),
    notes=(
        "Broadband absorber with very weak, very broad emission. Realistic role "
        "is as a FRET acceptor or dark quencher, or as a conductive and "
        "electrochemically active coating -- not as one of the addressable "
        "channels. At 30 nm it is also comparable in size to a small origami, "
        "so only a few fit per scaffold."
    ),
)

CATALOGUE = {
    item.name: item
    for item in (CITRIC_ACID_CD, RED_SHIFTED_CD, NIR_CD, CARBON_NANO_ONION)
}


def channels(*names: str) -> list[SpectralChannel]:
    """Spectral channels for the named components."""

    return [CATALOGUE[name].channel() for name in names]
