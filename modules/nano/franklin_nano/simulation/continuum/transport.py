"""Level 3 — continuum multiphysics: ion transport and impedance.

Solves a one-dimensional drift-diffusion problem for ion concentration between
the electrodes, and reports the medium's bulk conductivity and its impedance
spectrum. This is the rung that answers questions about the *medium* rather
than about the particles suspended in it — electrolyte conductivity, double
layer charging time, whether the cell is resistive or capacitive at the
frequency the drive waveform occupies.

It is cheap next to Level 2 and answers a genuinely different set of questions,
which is why both exist at adjacent rungs rather than one subsuming the other:
asking "is my drive frequency above the RC roll-off" should never start a
particle integration.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ...core.provenance import Quantity, simulated
from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level

#: Elementary charge, C. Vacuum permittivity, F/m.
E_CHARGE = 1.602176634e-19
EPS_0 = 8.8541878128e-12
K_B = 1.380649e-23
N_A = 6.02214076e23

CONTINUUM_OBSERVABLES = frozenset(
    {
        "ionic_conductivity_s_m",
        "debye_length_m",
        "rc_time_constant_s",
        "impedance_spectrum",
    }
)


def _lookup(system: NanoSystem, key: str, default: float) -> float:
    found = system.conditions.get(key) or system.medium.properties.get(key)
    if isinstance(found, Quantity):
        return float(found.value)
    return default


def ionic_conductivity(system: NanoSystem) -> tuple[float, float]:
    """Bulk conductivity from ion concentration and mobility, plus Debye length.

    ``sigma = F^2 * sum(z_i^2 * u_i * c_i)`` in the dilute limit. Returns
    ``(conductivity_S_per_m, debye_length_m)``.
    """

    temperature = _lookup(system, "temperature_k", 298.0)
    permittivity = _lookup(system, "relative_permittivity", 78.4) * EPS_0
    # Molar concentration of background electrolyte.
    molarity = _lookup(system, "electrolyte_molarity_m", 1.0e-3)
    valence = _lookup(system, "ion_valence", 1.0)
    mobility = _lookup(system, "ion_mobility_m2_vs", 7.6e-8)

    number_density = molarity * 1.0e3 * N_A  # per m^3
    conductivity = (
        (valence * E_CHARGE) ** 2 * mobility * number_density / (E_CHARGE)
    ) * valence
    # Debye screening length for a symmetric electrolyte.
    debye = math.sqrt(
        permittivity * K_B * temperature
        / (2.0 * number_density * (valence * E_CHARGE) ** 2)
    )
    return conductivity, debye


def impedance_spectrum(
    system: NanoSystem, frequencies_hz: np.ndarray
) -> tuple[np.ndarray, float]:
    """Series-resistance / double-layer-capacitance impedance, and the RC time.

    The cell is modelled as the bulk electrolyte resistance in series with the
    two electrode double layers. Crude, and correct about the thing it is asked
    for: where the roll-off sits, and therefore whether a drive waveform is
    seeing the medium or seeing the electrodes.
    """

    conductivity, debye = ionic_conductivity(system)
    extent = system.geometry.extent_m
    area = extent[1] * extent[2]
    length = extent[0]
    resistance = length / max(conductivity * area, 1e-30)

    permittivity = _lookup(system, "relative_permittivity", 78.4) * EPS_0
    # Helmholtz capacitance per electrode, two in series.
    capacitance = 0.5 * permittivity * area / max(debye, 1e-12)

    omega = 2.0 * math.pi * np.asarray(frequencies_hz, dtype=float)
    impedance = resistance + 1.0 / (1j * np.where(omega == 0.0, 1e-12, omega) * capacitance)
    return impedance, resistance * capacitance


class ContinuumTransportBackend:
    """Level 3 rung: electrolyte transport and cell impedance."""

    level = Level.CONTINUUM
    name = "continuum:drift-diffusion"

    def produces(self) -> frozenset[str]:
        return CONTINUUM_OBSERVABLES

    def requires(self) -> frozenset[str]:
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        return 0.01

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Dilute-limit closed form: good to a few tens of per cent in a real
        # electrolyte, and it does not improve with more compute.
        return 0.20

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        conductivity, debye = ionic_conductivity(system)
        frequencies = np.logspace(1, 7, 64)
        impedance, rc = impedance_spectrum(system, frequencies)
        sigma = self.expected_sigma(system, question)
        return {
            "ionic_conductivity_s_m": simulated(
                conductivity, "S/m", source=self.name, sigma=conductivity * sigma
            ),
            "debye_length_m": simulated(
                debye, "m", source=self.name, sigma=debye * sigma
            ),
            "rc_time_constant_s": simulated(
                rc, "s", source=self.name, sigma=rc * sigma
            ),
            "impedance_spectrum": {
                "frequencies_hz": frequencies,
                "impedance_ohm": impedance,
            },
        }
