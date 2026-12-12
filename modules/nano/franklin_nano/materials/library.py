"""Candidate material systems, built from commercially available components.

Section 12's constraint: no custom nanofabrication. Everything here is a
catalogue colloid in a catalogue electrolyte, so an experiment proposed against
one of these can actually be run.

Values carry their provenance. The particle sizes and zeta potentials are
supplier-stated (``literature``); the lumped electrical coefficients are
``specified`` starting points that the identification stage is expected to
replace with fitted values. Nothing here is ``measured`` — this module has
never seen an instrument.
"""

from __future__ import annotations

from ..core.provenance import literature, specified
from ..core.system import Electrode, Geometry, Medium, NanoSystem, Species

#: Cell used for every candidate: a 20 um interdigitated gap on glass, which is
#: an off-the-shelf electrode geometry.
CELL_EXTENT_M = (2.0e-6, 1.0e-6, 1.0e-6)


def _electrodes(n_probes: int = 6) -> list[Electrode]:
    length = CELL_EXTENT_M[0]
    array = [
        Electrode(
            name=f"probe_{i}",
            position_m=(length * (0.15 + 0.7 * i / max(n_probes - 1, 1)), 0.0, 0.0),
            role="sense",
        )
        for i in range(n_probes)
    ]
    return [
        Electrode(name="drive", position_m=(0.0, 0.0, 0.0), role="drive"),
        Electrode(name="ground", position_m=(length, 0.0, 0.0), role="ground"),
        *array,
    ]


def _water(molarity_m: float = 1.0e-3) -> Medium:
    return Medium(
        name="aqueous KCl",
        properties={
            "viscosity_pa_s": literature(
                1.0e-3, "Pa.s", source="CRC Handbook, water at 298 K"
            ),
            "relative_permittivity": literature(
                78.4, "dimensionless", source="CRC Handbook, water at 298 K"
            ),
            "electrolyte_molarity_m": specified(molarity_m, "mol/L"),
            "ion_mobility_m2_vs": literature(
                7.6e-8, "m^2/(V.s)", source="K+ limiting mobility, CRC Handbook"
            ),
        },
    )


def citrate_gold(
    *, volume_fraction: float = 0.02, radius_m: float = 5.0e-8
) -> NanoSystem:
    """Citrate-stabilised gold colloid — the workhorse candidate.

    Strongly charged, monodisperse, and sold by the millilitre. Its stability
    is set by the citrate double layer, which means the salt concentration is a
    real and easily varied control over how readily the particles aggregate —
    exactly the knob a reservoir's memory timescale should respond to.
    """

    return NanoSystem(
        name=f"citrate-Au {2 * radius_m * 1e9:.0f} nm at {volume_fraction:.1%}",
        geometry=Geometry(extent_m=CELL_EXTENT_M),
        medium=_water(),
        species=[
            Species(
                name="gold",
                kind="nanoparticle",
                properties={
                    "particle_radius_m": literature(
                        radius_m, "m", source="supplier size distribution, TEM"
                    ),
                    "zeta_potential_v": literature(
                        -0.035, "V", source="supplier certificate, pH 7"
                    ),
                    "electrophoretic_mobility_m2_vs": literature(
                        1.4e-8, "m^2/(V.s)", source="Smoluchowski from zeta"
                    ),
                },
            )
        ],
        electrodes=_electrodes(),
        concentrations={"gold": specified(volume_fraction, "volume_fraction")},
        interaction_models={"pair": "dlvo-screened-coulomb"},
        conditions={
            "temperature_k": specified(298.0, "K"),
            "debye_length_m": specified(9.6e-9, "m"),
            "repulsion_kt": specified(14.0, "kT"),
            "attraction_kt": specified(2.5, "kT"),
            "g_ion_s": specified(4.0e-8, "S"),
            "g_tunnel_s": specified(2.0e-6, "S"),
            "tunnel_decay_m": specified(2.0e-8, "m"),
        },
        fabrication=[
            "dilute stock colloid to target volume fraction in 1 mM KCl",
            "load 20 um interdigitated cell by capillary action",
            "seal to prevent evaporation over the measurement window",
        ],
        notes=(
            "Electrical coefficients are specified starting points, not "
            "measurements. Identification against a real cell is expected to "
            "move them."
        ),
    )


def polystyrene_latex(
    *, volume_fraction: float = 0.03, radius_m: float = 1.0e-7
) -> NanoSystem:
    """Sulfate-terminated polystyrene latex — cheaper, larger, slower."""

    system = citrate_gold(volume_fraction=volume_fraction, radius_m=radius_m)
    system.name = f"PS latex {2 * radius_m * 1e9:.0f} nm at {volume_fraction:.1%}"
    system.species = [
        Species(
            name="latex",
            kind="nanoparticle",
            properties={
                "particle_radius_m": literature(
                    radius_m, "m", source="supplier size distribution"
                ),
                "electrophoretic_mobility_m2_vs": literature(
                    4.0e-9, "m^2/(V.s)", source="supplier certificate"
                ),
            },
        )
    ]
    system.concentrations = {"latex": specified(volume_fraction, "volume_fraction")}
    # Larger and less conductive: tunnelling contributes far less.
    system.conditions["g_tunnel_s"] = specified(2.0e-7, "S")
    return system


CANDIDATES = {
    "citrate_gold": citrate_gold,
    "polystyrene_latex": polystyrene_latex,
}
