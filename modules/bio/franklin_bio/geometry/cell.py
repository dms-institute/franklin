"""Cell geometry: the two budgets a well-mixed model cannot express.

A flux-balance model has no size. It will happily report a respiratory flux
requiring more enzyme than the membrane has room for, and a proteome that would
not fit in the cytoplasm, because neither area nor volume appears anywhere in
the stoichiometry.

Both are real, both are computable from the flux solution, and both are the
kind of cross-domain constraint that kills a design the metabolic model passes:

* **Membrane area.** Respiration is membrane-embedded. Flux divided by
  per-complex turnover gives a complex count, times a footprint gives an area,
  and the envelope has a finite one.
* **Cytoplasmic volume.** Ribosomes and protein occupy space, and cytoplasm is
  already crowded at 300-400 mg/mL. A proteome that fits the ATP budget may
  still not fit the cell.

Geometry also gives the render something true to draw. Cell size and ribosome
count both rise with growth rate — the classical bacterial growth law — so a
slower-growing cell is genuinely smaller and emptier, and a picture of it is
showing a result rather than illustrating one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from ..core.provenance import Evidence, EvidenceAudit, Parameter


def parameters() -> list[Parameter]:
    """Geometric constants, tiered like everything else."""

    return [
        Parameter(
            "cell_diameter_um", 0.9, "um", Evidence.MEASURED_IN_RELATED,
            source_organism="Escherichia coli",
            source="rod diameter, largely growth-rate independent", sigma=0.1,
        ),
        Parameter(
            "volume_at_unit_growth_um3", 1.0, "um^3", Evidence.MEASURED_IN_RELATED,
            source_organism="Escherichia coli",
            source="cell volume at 1/h, bacterial growth law", sigma=0.3,
        ),
        Parameter(
            "volume_doubling_per_growth", 1.1, "dimensionless",
            Evidence.MEASURED_IN_RELATED, source_organism="Escherichia coli",
            source="exponent of volume against growth rate", sigma=0.2,
        ),
        Parameter(
            "ribosome_diameter_nm", 21.0, "nm", Evidence.MEASURED_IN_VITRO,
            source="70S ribosome, cryo-EM", sigma=1.0,
        ),
        Parameter(
            "ribosomes_per_growth_rate", 12000.0, "ribosomes/(1/h)",
            Evidence.MEASURED_IN_RELATED, source_organism="Escherichia coli",
            source="ribosome content rises linearly with growth rate", sigma=4000.0,
        ),
        Parameter(
            "respiratory_turnover_per_s", 300.0, "1/s", Evidence.ESTIMATED,
            source="electron-transport complex turnover, order of magnitude",
            sigma=200.0,
        ),
        Parameter(
            "respiratory_footprint_nm2", 50.0, "nm^2", Evidence.ESTIMATED,
            source="membrane cross-section per respiratory unit", sigma=25.0,
        ),
        Parameter(
            "max_membrane_occupancy", 0.75, "fraction", Evidence.ASSUMED,
            source="packing limit before the bilayer cannot function",
        ),
        Parameter(
            "max_crowding_fraction", 0.40, "volume fraction", Evidence.ESTIMATED,
            source="cytoplasm at 300-400 mg/mL macromolecule", sigma=0.05,
        ),
        Parameter(
            "cells_per_gdw", 5.0e11, "cells/gDW", Evidence.ESTIMATED,
            source="dry mass per cell, order of magnitude", sigma=2.0e11,
        ),
        Parameter(
            "max_growth_rate_per_h", 2.0, "1/h", Evidence.MEASURED_IN_RELATED,
            source_organism="Escherichia coli",
            source="fastest observed growth, rich medium, ~20 min doubling",
            sigma=0.3,
        ),
    ]


AVOGADRO = 6.02214076e23


@dataclass(slots=True)
class CellGeometry:
    """A cell sized for its growth rate, with both budgets evaluated."""

    growth_rate_per_h: float
    diameter_um: float
    length_um: float
    volume_um3: float
    surface_um2: float
    ribosomes: int
    ribosome_volume_fraction: float
    protein_volume_fraction: float
    crowding_fraction: float
    respiratory_complexes: float
    membrane_area_required_um2: float
    membrane_occupancy: float
    audit: EvidenceAudit | None = None
    notes: list[str] = field(default_factory=list)

    def cylinder_length_um(self) -> float:
        """Straight section, excluding the hemispherical caps."""

        return max(0.0, self.length_um - self.diameter_um)

    def membrane_ok(self) -> tuple[bool, str]:
        limit = 0.75
        if self.membrane_occupancy > limit:
            return False, (
                f"respiration needs {self.membrane_area_required_um2:.2f} um^2 of "
                f"membrane against {self.surface_um2:.2f} available "
                f"({self.membrane_occupancy * 100:.0f}% occupancy, limit "
                f"{limit * 100:.0f}%): the flux solution requires more "
                "respiratory chain than the envelope can hold"
            )
        return True, (
            f"{self.membrane_occupancy * 100:.0f}% of the envelope is respiratory "
            "chain"
        )

    def growth_plausible(self) -> tuple[bool, str]:
        """Whether the growth rate the flux model reports is physically possible.

        Added because the render found what the number hid. A flux solution of
        4.63 /h is a 9-minute doubling time, roughly twice the fastest growth
        ever measured in this organism — and it reads as unremarkable until the
        geometry turns it into a 20 um rod, which is obviously not E. coli.

        The metabolic model has no notion of a maximum growth rate, so nothing
        upstream could have caught this. Geometry is where it becomes visible,
        which is the argument for computing it.
        """

        limit = 2.0
        if self.growth_rate_per_h > limit:
            doubling = 60.0 * math.log(2.0) / max(self.growth_rate_per_h, 1e-9)
            return False, (
                f"growth {self.growth_rate_per_h:.2f} /h is a {doubling:.1f} min "
                f"doubling time against a measured maximum near {limit:.1f} /h "
                f"({60.0 * math.log(2.0) / limit:.0f} min). The flux model has no "
                "maximum growth rate, so this is only visible once the geometry "
                "is computed — suspect the biomass stoichiometry"
            )
        return True, f"growth {self.growth_rate_per_h:.2f} /h is physically attainable"

    def crowding_ok(self) -> tuple[bool, str]:
        limit = 0.40
        if self.crowding_fraction > limit:
            return False, (
                f"macromolecules occupy {self.crowding_fraction * 100:.0f}% of "
                f"cytoplasm against a {limit * 100:.0f}% packing limit: the "
                "proteome fits the ATP budget but not the cell"
            )
        return True, (
            f"cytoplasm {self.crowding_fraction * 100:.0f}% occupied, within the "
            "packing limit"
        )

    def as_dict(self) -> dict[str, Any]:
        membrane_ok, membrane_note = self.membrane_ok()
        crowding_ok, crowding_note = self.crowding_ok()
        growth_ok, growth_note = self.growth_plausible()
        return {
            "growth_plausible": growth_ok,
            "growth_note": growth_note,
            "growth_rate_per_h": round(self.growth_rate_per_h, 4),
            "diameter_um": round(self.diameter_um, 3),
            "length_um": round(self.length_um, 3),
            "volume_um3": round(self.volume_um3, 4),
            "surface_um2": round(self.surface_um2, 4),
            "ribosomes": self.ribosomes,
            "ribosome_volume_fraction": round(self.ribosome_volume_fraction, 4),
            "protein_volume_fraction": round(self.protein_volume_fraction, 4),
            "crowding_fraction": round(self.crowding_fraction, 4),
            "respiratory_complexes": int(self.respiratory_complexes),
            "membrane_area_required_um2": round(self.membrane_area_required_um2, 4),
            "membrane_occupancy": round(self.membrane_occupancy, 4),
            "membrane_ok": membrane_ok,
            "membrane_note": membrane_note,
            "crowding_ok": crowding_ok,
            "crowding_note": crowding_note,
            "audit": self.audit.as_dict() if self.audit else None,
            "notes": list(self.notes),
        }


def size_cell(
    growth_rate_per_h: float,
    *,
    respiratory_flux_mmol_gdw_h: float = 0.0,
    protein_mass_fraction: float = 0.55,
) -> CellGeometry:
    """Size a cell for its growth rate and evaluate both budgets.

    Volume follows the bacterial growth law — a faster cell is a bigger cell —
    and ribosome content rises with it. That is why the same organism drawn at
    two growth rates is visibly a different object, and why the picture carries
    information rather than decorating a number.
    """

    growth = max(growth_rate_per_h, 1e-6)
    diameter = 0.9
    volume = 1.0 * (2.0 ** (1.1 * (growth - 1.0)))
    volume = max(volume, 0.2)

    # Spherocylinder: two hemispherical caps plus a cylinder.
    cap_volume = (math.pi / 6.0) * diameter**3
    radius = diameter / 2.0
    cylinder_volume = max(volume - cap_volume, 0.0)
    cylinder_length = cylinder_volume / (math.pi * radius**2)
    length = cylinder_length + diameter
    surface = math.pi * diameter * cylinder_length + math.pi * diameter**2

    ribosomes = int(12000.0 * growth)
    ribosome_radius_um = 21.0e-3 / 2.0
    ribosome_volume = ribosomes * (4.0 / 3.0) * math.pi * ribosome_radius_um**3
    ribosome_fraction = ribosome_volume / volume

    # Bulk protein beyond ribosomes, from the usual dry-mass split at ~1.1 g/mL.
    protein_fraction = protein_mass_fraction * 0.30
    crowding = min(0.95, ribosome_fraction + protein_fraction)

    # Respiration: flux -> molecules per second -> complexes -> area.
    per_cell_mol_per_h = (respiratory_flux_mmol_gdw_h * 1e-3) / 5.0e11
    per_cell_per_s = per_cell_mol_per_h * AVOGADRO / 3600.0
    complexes = per_cell_per_s / 300.0
    area_required = complexes * 50.0 * 1e-6  # nm^2 -> um^2
    occupancy = area_required / surface if surface > 0 else math.inf

    notes: list[str] = []
    if growth_rate_per_h <= 0.0:
        notes.append("no growth; geometry is the minimum-size fallback")

    return CellGeometry(
        growth_rate_per_h=growth_rate_per_h,
        diameter_um=diameter,
        length_um=length,
        volume_um3=volume,
        surface_um2=surface,
        ribosomes=ribosomes,
        ribosome_volume_fraction=ribosome_fraction,
        protein_volume_fraction=protein_fraction,
        crowding_fraction=crowding,
        respiratory_complexes=complexes,
        membrane_area_required_um2=area_required,
        membrane_occupancy=occupancy,
        audit=EvidenceAudit(result="cell_geometry", parameters=parameters()),
        notes=notes,
    )
