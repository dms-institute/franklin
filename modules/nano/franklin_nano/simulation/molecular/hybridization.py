"""DNA duplex thermodynamics: the addressing layer's physics.

For DNA-based systems the address space is sequence space, and what makes an
address *work* is that a strand binds its intended partner far more strongly
than anything else in the pot. So the load-bearing calculation is not folding —
it is the free energy of hybridisation, and the margin between the intended
duplex and the worst unintended one.

Uses the unified nearest-neighbour model: duplex stability is the sum of
stacking terms over adjacent base pairs plus initiation and terminal
corrections. Parameters are the published unified set (SantaLucia, PNAS 1998);
they are literature values and are labelled as such.

This runs in microseconds, which changes the ladder's economics completely. For
a colloid, "go deeper" meant DFT and hours; here the deep rung is a table
lookup and a sum, so there is no reason to answer a binding question with
anything cruder.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

#: Gas constant, cal/(mol.K).
R_CAL = 1.98720425864083

#: Unified nearest-neighbour parameters: enthalpy (kcal/mol) and entropy
#: (cal/mol/K) for each 5'->3' dinucleotide stacked on its complement.
#: SantaLucia J. (1998) PNAS 95:1460-1465.
NN_PARAMETERS: dict[str, tuple[float, float]] = {
    "AA": (-7.9, -22.2),
    "AT": (-7.2, -20.4),
    "TA": (-7.2, -21.3),
    "CA": (-8.5, -22.7),
    "GT": (-8.4, -22.4),
    "CT": (-7.8, -21.0),
    "GA": (-8.2, -22.2),
    "CG": (-10.6, -27.2),
    "GC": (-9.8, -24.4),
    "GG": (-8.0, -19.9),
}

#: Initiation terms, keyed by whether the terminal base pair is G/C or A/T.
INITIATION: dict[str, tuple[float, float]] = {
    "GC": (0.1, -2.8),
    "AT": (2.3, 4.1),
}

COMPLEMENT = str.maketrans("ACGT", "TGCA")


def _canonical(pair: str) -> tuple[float, float]:
    """Look up a dinucleotide, using the reverse complement when needed.

    Only ten of the sixteen dinucleotides are independent: a duplex read from
    the other strand gives the same stack. ``GT`` and ``AC`` are the same
    physical stacking interaction.
    """

    if pair in NN_PARAMETERS:
        return NN_PARAMETERS[pair]
    mirrored = pair.translate(COMPLEMENT)[::-1]
    if mirrored in NN_PARAMETERS:
        return NN_PARAMETERS[mirrored]
    raise KeyError(f"no nearest-neighbour parameters for {pair!r}")


def reverse_complement(sequence: str) -> str:
    return sequence.upper().translate(COMPLEMENT)[::-1]


def validate(sequence: str) -> str:
    sequence = sequence.upper().strip()
    if not sequence:
        raise ValueError("empty sequence")
    unknown = set(sequence) - set("ACGT")
    if unknown:
        raise ValueError(
            f"sequence contains non-ACGT characters: {sorted(unknown)}"
        )
    return sequence


@dataclass(frozen=True, slots=True)
class DuplexThermodynamics:
    sequence: str
    delta_h_kcal_mol: float
    delta_s_cal_mol_k: float
    delta_g37_kcal_mol: float
    melting_temperature_c: float
    sodium_equivalent_m: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "length_nt": len(self.sequence),
            "delta_h_kcal_mol": round(self.delta_h_kcal_mol, 3),
            "delta_s_cal_mol_k": round(self.delta_s_cal_mol_k, 3),
            "delta_g37_kcal_mol": round(self.delta_g37_kcal_mol, 3),
            "melting_temperature_c": round(self.melting_temperature_c, 2),
            "sodium_equivalent_m": self.sodium_equivalent_m,
        }


def sodium_equivalent(
    *, sodium_m: float = 0.0, magnesium_m: float = 0.0
) -> float:
    """Monovalent-equivalent ionic strength for the salt correction.

    Divalent magnesium stabilises a duplex far more effectively than sodium at
    equal molarity, and DNA origami buffers are magnesium-dominated, so a model
    that only understood sodium would systematically mis-predict every melting
    temperature in an origami design. The square-root form is the usual
    empirical conversion.
    """

    return sodium_m + 3.3 * math.sqrt(max(magnesium_m, 0.0))


def duplex(
    sequence: str,
    *,
    strand_molarity: float = 1.0e-6,
    sodium_m: float = 0.05,
    magnesium_m: float = 0.0125,
    self_complementary: bool = False,
) -> DuplexThermodynamics:
    """Thermodynamics of ``sequence`` hybridised to its perfect complement."""

    sequence = validate(sequence)
    if len(sequence) < 2:
        raise ValueError("a duplex needs at least two bases")

    delta_h = 0.0
    delta_s = 0.0
    for index in range(len(sequence) - 1):
        enthalpy, entropy = _canonical(sequence[index : index + 2])
        delta_h += enthalpy
        delta_s += entropy

    for terminus in (sequence[0], sequence[-1]):
        key = "GC" if terminus in "GC" else "AT"
        enthalpy, entropy = INITIATION[key]
        delta_h += enthalpy
        delta_s += entropy

    salt = sodium_equivalent(sodium_m=sodium_m, magnesium_m=magnesium_m)
    if salt > 0.0:
        # Entropic salt correction, per phosphate.
        delta_s += 0.368 * (len(sequence) - 1) * math.log(salt)

    # Melting temperature. The concentration term differs by a factor of four
    # for a self-complementary strand, which anneals to itself rather than to a
    # partner present at the same concentration.
    divisor = 1.0 if self_complementary else 4.0
    denominator = delta_s + R_CAL * math.log(max(strand_molarity, 1e-15) / divisor)
    melting_k = (delta_h * 1000.0) / denominator if denominator != 0.0 else float("nan")

    delta_g37 = delta_h - (310.15 * delta_s / 1000.0)
    return DuplexThermodynamics(
        sequence=sequence,
        delta_h_kcal_mol=delta_h,
        delta_s_cal_mol_k=delta_s,
        delta_g37_kcal_mol=delta_g37,
        melting_temperature_c=melting_k - 273.15,
        sodium_equivalent_m=salt,
    )


def longest_complementary_run(a: str, b: str) -> int:
    """Longest stretch of ``a`` that is complementary to somewhere in ``b``.

    A cheap, conservative proxy for spurious binding. It ignores bulges and
    mismatched interiors, so it *under*-reports crosstalk risk; a design that
    fails on this measure would also fail a full secondary-structure
    calculation, which makes it a useful first filter rather than a verdict.
    """

    a = validate(a)
    target = reverse_complement(validate(b))
    best = 0
    for start in range(len(a)):
        for length in range(best + 1, len(a) - start + 1):
            if a[start : start + length] in target:
                best = length
            else:
                break
    return best


@dataclass(slots=True)
class OrthogonalityReport:
    """How cleanly a set of addresses separates from one another."""

    n_addresses: int
    intended_delta_g: list[float]
    worst_crosstalk_run: int
    worst_pair: tuple[str, str] | None
    margin_kcal_mol: float
    crosstalk_delta_g: float

    def acceptable(self, *, required_margin: float = 4.0) -> tuple[bool, str]:
        """Whether the address set is usable.

        The margin is what matters, not the absolute binding energy. Addresses
        that all bind strongly but differ by less than a few kcal/mol will
        cross-talk at any temperature where any of them work.
        """

        if self.margin_kcal_mol < required_margin:
            return False, (
                f"only {self.margin_kcal_mol:.1f} kcal/mol separates the intended "
                f"duplex from the worst spurious one (need {required_margin:.1f}); "
                f"worst pair {self.worst_pair} shares a "
                f"{self.worst_crosstalk_run}-base complementary run"
            )
        return True, (
            f"{self.n_addresses} addresses with a {self.margin_kcal_mol:.1f} "
            "kcal/mol margin over the worst crosstalk"
        )

    def as_dict(self) -> dict[str, Any]:
        ok, reason = self.acceptable()
        return {
            "n_addresses": self.n_addresses,
            "worst_crosstalk_run_nt": self.worst_crosstalk_run,
            "worst_pair": list(self.worst_pair) if self.worst_pair else None,
            "margin_kcal_mol": round(self.margin_kcal_mol, 3),
            "crosstalk_delta_g_kcal_mol": round(self.crosstalk_delta_g, 3),
            "mean_intended_delta_g_kcal_mol": (
                round(sum(self.intended_delta_g) / len(self.intended_delta_g), 3)
                if self.intended_delta_g
                else None
            ),
            "orthogonal": ok,
            "verdict": reason,
        }


def orthogonality(
    addresses: list[str],
    *,
    sodium_m: float = 0.05,
    magnesium_m: float = 0.0125,
) -> OrthogonalityReport:
    """Score a set of sequence addresses for mutual interference.

    This is the addressability contract for a DNA-based system: how many
    independent handles you actually have, as opposed to how many you named.
    """

    addresses = [validate(item) for item in addresses]
    intended = [
        duplex(item, sodium_m=sodium_m, magnesium_m=magnesium_m).delta_g37_kcal_mol
        for item in addresses
    ]

    worst_run = 0
    worst_pair: tuple[str, str] | None = None
    for i, first in enumerate(addresses):
        for j, second in enumerate(addresses):
            if i == j:
                continue
            run = longest_complementary_run(first, second)
            if run > worst_run:
                worst_run, worst_pair = run, (first, second)

    if worst_run >= 2 and worst_pair is not None:
        # Free energy of the spurious duplex the shared run would form.
        shared = None
        target = reverse_complement(worst_pair[1])
        for start in range(len(worst_pair[0]) - worst_run + 1):
            candidate = worst_pair[0][start : start + worst_run]
            if candidate in target:
                shared = candidate
                break
        crosstalk = (
            duplex(shared, sodium_m=sodium_m, magnesium_m=magnesium_m).delta_g37_kcal_mol
            if shared
            else 0.0
        )
    else:
        crosstalk = 0.0

    weakest_intended = max(intended) if intended else 0.0
    # Both are negative; the margin is how much more favourable the intended
    # duplex is than the spurious one.
    margin = crosstalk - weakest_intended
    return OrthogonalityReport(
        n_addresses=len(addresses),
        intended_delta_g=intended,
        worst_crosstalk_run=worst_run,
        worst_pair=worst_pair,
        margin_kcal_mol=margin,
        crosstalk_delta_g=crosstalk,
    )
