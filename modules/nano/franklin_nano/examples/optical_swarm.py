"""A DNA-origami-scaffolded optical sensor/emitter swarm, checked.

Runs the gates against the combination of DNA origami as scaffold, carbon dots
as emitters and sensors, and carbon nano-onions as quenchers. Reports what
passes, what blocks, and — where a gate fails — which substitution fixes it.

Run with::

    PYTHONPATH=modules/nano python -m franklin_nano.examples.optical_swarm
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ..compatibility.optical import check_optical_swarm, penetration_depth_mm
from ..materials.carbon import CATALOGUE, channels
from ..simulation.molecular.hybridization import duplex, orthogonality
from ..simulation.photophysics.transfer import placement_tolerance

OUTPUT_DIR = Path("runs/nano")


def _print(report, title: str) -> None:
    print(f"\n== {title}")
    for finding in report.findings:
        mark = "pass" if finding.passed else "BLOCK"
        print(f"  [{mark:5s}] {finding.check}")
        print(f"          {finding.detail}")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out: dict[str, Any] = {"schema": "franklin_nano.optical_swarm.v1"}

    print("== mechanism choice: why the scaffold precision question resolves")
    tolerance = placement_tolerance(
        placement_sigma_nm=2.0, nominal_separation_nm=5.0, forster_nm=5.0
    )
    out["mechanism"] = tolerance.as_dict()
    print(f"  {tolerance.verdict()[1]}")
    print(
        f"  ratio of sensitivities: tunnelling is "
        f"{out['mechanism']['mechanism_ratio']:.0f}x more placement-sensitive "
        "than FRET"
    )

    print("\n== optical window")
    for name, component in CATALOGUE.items():
        depth = penetration_depth_mm(component.emission_nm)
        print(
            f"  {name:8s} emits {component.emission_nm:5.0f} nm  "
            f"-> 1/e depth {depth:5.2f} mm  QY {component.quantum_yield.value:.2f}"
        )

    # Design A: the obvious build. Blue carbon dots on origami.
    naive = check_optical_swarm(
        channels("CD-blue", "CD-red", "CNO"),
        placement_sigma_nm=2.0,
        nominal_separation_nm=5.0,
        forster_nm=5.0,
        required_depth_mm=2.0,
        singlet_oxygen_yield=float(CATALOGUE["CD-blue"].singlet_oxygen_yield.value),
        scaffold="dna",
        photons_before_bleaching=float(
            CATALOGUE["CD-blue"].photons_before_bleaching.value
        ),
        readout_photons_per_sample=1e3,
        samples_required=1e4,
        reconfiguration_s=10.0,
        readout_s=1e-3,
    )
    _print(naive, "design A: blue + red carbon dots on DNA origami")
    out["design_a"] = naive.as_dict()

    # Design B: near-infrared emitters, ensemble readout, and a depth target
    # set by what optics can actually do rather than by what would be nice.
    revised = check_optical_swarm(
        channels("CD-nir"),
        placement_sigma_nm=2.0,
        nominal_separation_nm=2.5,
        forster_nm=5.0,
        readout_mode="ensemble",
        ensemble_size=1000,
        required_depth_mm=0.5,
        singlet_oxygen_yield=float(CATALOGUE["CD-nir"].singlet_oxygen_yield.value),
        scaffold="silicified_dna",
        photons_before_bleaching=float(
            CATALOGUE["CD-nir"].photons_before_bleaching.value
        ),
        readout_photons_per_sample=1e2,
        samples_required=1e4,
        reconfiguration_s=10.0,
        readout_s=1e-3,
    )
    _print(
        revised,
        "design B: NIR only, silicified scaffold, ensemble readout of 1000, "
        "0.5 mm depth target",
    )
    out["design_b"] = revised.as_dict()

    print("\n== the constraint that does not negotiate")
    print("  1/e depth by band, and what it means for where the swarm can live:")
    for wavelength in (450.0, 640.0, 820.0, 1300.0):
        depth = penetration_depth_mm(wavelength)
        print(f"    {wavelength:6.0f} nm -> {depth:5.2f} mm")
    print(
        "  Even the best near-infrared window gives roughly a millimetre. An "
        "optical swarm is therefore a cortical-surface or implanted-waveguide "
        "architecture, not a deep-brain one -- no emitter choice changes this, "
        "because the limit is the tissue rather than the particle."
    )

    print("\n== addressing: sequence orthogonality for eight handles")
    addresses = [
        "CGTACGATCGTA",
        "GGCATTACGCAT",
        "TTGCAGCTAAGC",
        "ACCGTTAGCCTA",
        "GATCCGTAAGGC",
        "TACGGCATTCGA",
        "CAGTTCGGATCA",
        "AGGCTTACGTCA",
    ]
    report = orthogonality(addresses)
    out["addressing"] = report.as_dict()
    ok, reason = report.acceptable()
    print(f"  [{'pass' if ok else 'BLOCK'}] {reason}")
    example = duplex(addresses[0])
    print(
        f"  example handle {addresses[0]}: Tm {example.melting_temperature_c:.1f} C, "
        f"dG37 {example.delta_g37_kcal_mol:.1f} kcal/mol "
        f"(Na-equivalent {example.sodium_equivalent_m:.3f} M)"
    )

    path = OUTPUT_DIR / "optical_swarm.json"
    path.write_text(json.dumps(out, indent=2, default=str))
    print(f"\nwrote {path}")
    return 0 if revised.passed() else 1


if __name__ == "__main__":
    sys.exit(main())
