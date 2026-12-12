"""DNA origami as a declared structure with a finite budget.

An origami is a scaffold strand folded by staples, and what a designer actually
spends is *sites*: a fixed number of addressable positions, each occupying real
area, each needing an orthogonal sequence handle. Almost every disappointment
with origami-scaffolded systems traces to overspending one of those three
budgets — more sites than the scaffold has staples, more cargo area than the
surface has, or more handles than sequence space can keep orthogonal.

So this module keeps the budgets explicit and checkable rather than leaving
them as a diagram.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from ..core.provenance import Quantity, literature, specified

#: Rise per base pair along a duplex, m. B-form DNA.
RISE_PER_BP_M = 0.34e-9

#: Duplex diameter including hydration, m. Sets the packing pitch of a bundle.
HELIX_DIAMETER_M = 2.4e-9

#: Typical staple length. A scaffold is consumed in units of this.
STAPLE_LENGTH_NT = 32

#: Common scaffolds and their lengths in nucleotides.
SCAFFOLDS: dict[str, int] = {
    "m13mp18": 7249,
    "p7560": 7560,
    "p8064": 8064,
    "p8634": 8634,
}


@dataclass(slots=True)
class AttachmentSite:
    """One addressable position on the origami."""

    name: str
    handle: str            # the single-stranded extension acting as its address
    position_nm: tuple[float, float]
    cargo: str = ""
    #: Positional uncertainty of the attached cargo. Dominated by linker
    #: flexibility rather than by the scaffold, which is why a rigid attachment
    #: is worth the trouble when the coupling is distance-sensitive.
    placement_sigma_nm: float = 2.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "handle": self.handle,
            "position_nm": list(self.position_nm),
            "cargo": self.cargo,
            "placement_sigma_nm": self.placement_sigma_nm,
        }


@dataclass(slots=True)
class DnaOrigami:
    """A folded scaffold with attachment sites and its operating buffer."""

    name: str
    scaffold: str = "m13mp18"
    shape: str = "flat_sheet"
    #: Footprint of the folded object.
    extent_nm: tuple[float, float] = (60.0, 90.0)
    sites: list[AttachmentSite] = field(default_factory=list)
    magnesium_m: Quantity = field(
        default_factory=lambda: specified(0.0125, "mol/L")
    )
    sodium_m: Quantity = field(default_factory=lambda: specified(0.005, "mol/L"))
    temperature_c: Quantity = field(default_factory=lambda: specified(37.0, "degC"))
    nuclease_environment: str = "buffer"   # buffer | serum | in_vivo
    coating: str = "none"                  # none | oligolysine_peg | silica

    def scaffold_length_nt(self) -> int:
        if self.scaffold not in SCAFFOLDS:
            raise KeyError(
                f"unknown scaffold {self.scaffold!r}; known: {sorted(SCAFFOLDS)}"
            )
        return SCAFFOLDS[self.scaffold]

    def staple_count(self) -> int:
        """How many staples the scaffold supports, and therefore how many
        positions exist to address at all."""

        return self.scaffold_length_nt() // STAPLE_LENGTH_NT

    def area_nm2(self) -> float:
        return self.extent_nm[0] * self.extent_nm[1]

    def handles(self) -> list[str]:
        return [site.handle for site in self.sites if site.handle]

    def buffer_summary(self) -> str:
        return (
            f"{float(self.magnesium_m.value) * 1e3:.1f} mM Mg2+, "
            f"{float(self.sodium_m.value) * 1e3:.1f} mM Na+, "
            f"{float(self.temperature_c.value):.0f} C"
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "scaffold": self.scaffold,
            "scaffold_length_nt": self.scaffold_length_nt(),
            "staple_count": self.staple_count(),
            "shape": self.shape,
            "extent_nm": list(self.extent_nm),
            "area_nm2": self.area_nm2(),
            "n_sites": len(self.sites),
            "sites": [site.as_dict() for site in self.sites],
            "buffer": self.buffer_summary(),
            "nuclease_environment": self.nuclease_environment,
            "coating": self.coating,
        }


def flat_sheet(
    name: str = "origami",
    *,
    n_sites: int = 8,
    extent_nm: tuple[float, float] = (60.0, 90.0),
    handles: list[str] | None = None,
    cargo: str = "CD-nir",
    placement_sigma_nm: float = 2.0,
) -> DnaOrigami:
    """A rectangular sheet with sites on a regular grid.

    The grid pitch is derived from the footprint and site count rather than
    chosen, so a design that asks for more sites than the sheet can space out
    produces a pitch the checks will reject instead of a picture that looks
    fine.
    """

    handles = handles or []
    columns = max(1, int(math.ceil(math.sqrt(n_sites))))
    rows = max(1, int(math.ceil(n_sites / columns)))
    sites: list[AttachmentSite] = []
    for index in range(n_sites):
        row, column = divmod(index, columns)
        x = extent_nm[0] * (column + 0.5) / columns
        y = extent_nm[1] * (row + 0.5) / rows
        sites.append(
            AttachmentSite(
                name=f"site_{index}",
                handle=handles[index] if index < len(handles) else "",
                position_nm=(x, y),
                cargo=cargo,
                placement_sigma_nm=placement_sigma_nm,
            )
        )
    return DnaOrigami(name=name, extent_nm=extent_nm, sites=sites)


def site_pitch_nm(origami: DnaOrigami) -> float:
    """Nearest-neighbour spacing of the attachment sites."""

    positions = [site.position_nm for site in origami.sites]
    if len(positions) < 2:
        return float("inf")
    best = float("inf")
    for i, first in enumerate(positions):
        for second in positions[i + 1 :]:
            best = min(best, math.dist(first, second))
    return best


#: Half-life of an uncoated origami, hours, by environment. Literature-typical;
#: coatings extend these substantially and are applied as multipliers.
NUCLEASE_HALF_LIFE_H: dict[str, float] = {
    "buffer": 720.0,
    "serum": 1.5,
    "in_vivo": 0.5,
}

COATING_PROTECTION: dict[str, float] = {
    "none": 1.0,
    "oligolysine_peg": 20.0,
    "silica": 100.0,
}


def survival_half_life_h(origami: DnaOrigami) -> Quantity:
    """Expected half-life of the structure in its stated environment."""

    base = NUCLEASE_HALF_LIFE_H.get(origami.nuclease_environment)
    if base is None:
        raise KeyError(
            f"unknown environment {origami.nuclease_environment!r}; "
            f"known: {sorted(NUCLEASE_HALF_LIFE_H)}"
        )
    factor = COATING_PROTECTION.get(origami.coating)
    if factor is None:
        raise KeyError(
            f"unknown coating {origami.coating!r}; known: {sorted(COATING_PROTECTION)}"
        )
    return literature(
        base * factor,
        "h",
        source=(
            f"nuclease half-life in {origami.nuclease_environment} "
            f"with {origami.coating} coating"
        ),
        sigma=base * factor * 0.5,
    )
