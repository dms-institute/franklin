"""Section 12's MVP, end to end.

Runs the whole loop against the simulator: declare candidates, let the ladder
choose how to evaluate them, characterise the medium, benchmark it, search the
design space, verify the winner at full fidelity, and write the result.

What it does *not* do is claim the MVP's success criterion has been met. That
criterion says Franklin produces a modification that **experimentally** improves
a computational metric, and there is no instrument attached to this checkout —
so the loop runs, and the final comparison against reality is reported as
unavailable rather than quietly satisfied by comparing the simulator with
itself.

Run with::

    PYTHONPATH=modules/nano python -m franklin_nano.examples.mvp_colloidal_reservoir

Expect a long run: 44 minutes on four laptop cores.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from ..benchmarks import reservoir
from ..computational_matter import metrics as cm
from ..core.provenance import specified
from ..core.question import Question
from ..core.system import NanoSystem
from ..experiments.experiment import (
    Experiment,
    HardwareBackend,
    SimulationBackend,
    Waveform,
    run as run_experiment,
)
from ..hardware.instruments import summary as instrument_summary
from ..materials.library import citrate_gold
from ..neural_field import metrics as nf
from ..optimization.loop import DesignSpace, optimise
from ..simulation.ladder import capabilities, default_ladder
from ..simulation.particle.brownian import resolve_parameters, simulate

OUTPUT_DIR = Path("runs/nano")

#: Protocol settled by the diagnostics recorded in ``particle/brownian.py``.
#:
#: ``DT_S`` is small enough that the displacement cap never binds; runs where it
#: does are reported unstable and scored as invalid rather than as bad designs.
#:
#: ``OBSERVE_EVERY`` sits in the *contracting* half of the operating window. A
#: sweep of the sample interval against structural relaxation found the two
#: failure modes bracket the space rather than leaving a good region between
#: them: at 1.6 us the medium contracts (fading memory 0.48-0.68) but the drive
#: explains only ~6% of state variance, and at 12.8-51 us the coupling is
#: strong but two different drives decorrelate completely (divergence ~1.0), so
#: there is nothing left to remember. Matching the drive timescale to
#: relaxation - the obvious move, and one this module tested twice - does not
#: open a window: memory capacity measured 0.041, 0.070 and 0.038 at relaxation
#: ratios of 22, 5.6 and 2.8.
#:
#: The contracting end is chosen because it is the one whose measurements are
#: trustworthy, not because it performs better.
DT_S = 2.0e-7
OBSERVE_EVERY = 8
SAMPLES = 260


def candidate(
    *,
    volume_fraction: float = 0.30,
    amplitude_v: float = 0.5,
    radius_m: float = 2.5e-8,
    box_m: float = 0.45e-6,
    molarity: float = 1.0e-5,
) -> NanoSystem:
    system = citrate_gold(volume_fraction=volume_fraction, radius_m=radius_m)
    system.geometry.extent_m = (box_m, box_m * 0.45, box_m * 0.45)
    system.medium.properties["electrolyte_molarity_m"] = specified(molarity, "mol/L")
    system.conditions["tunnel_decay_m"] = specified(0.8 * radius_m, "m")
    system.conditions["repulsion_kt"] = specified(3.0, "kT")
    system.conditions["drive_amplitude_v"] = specified(amplitude_v, "V")
    return system


def characterise(system: NanoSystem, *, seed: int = 7) -> dict[str, Any]:
    """Three trajectories, the full battery, the neural-field view, benchmarks."""

    params, _ = resolve_parameters(system)
    amplitude = float(system.conditions["drive_amplitude_v"].value)
    rng = np.random.default_rng(seed)
    drive = rng.uniform(0.0, amplitude, size=SAMPLES)
    contrast = rng.uniform(0.0, amplitude, size=SAMPLES)
    kw = dict(dt_s=DT_S, observe_every=OBSERVE_EVERY, seed=seed)

    nominal = simulate(system, drive_waveform=drive, init_seed=seed, **kw)
    perturbed = simulate(system, drive_waveform=drive, init_seed=seed + 991, **kw)
    contrasted = simulate(system, drive_waveform=contrast, init_seed=seed, **kw)

    profile = cm.profile(
        drive,
        nominal.channels,
        nominal.times_s,
        conductance=nominal.conductance_s,
        perturbed_states=perturbed.channels,
        contrast_states=contrasted.channels,
    )
    box = system.geometry.extent_m
    n_probes = nominal.channels.shape[1] - 1
    probe_x = np.linspace(0.15 * box[0], 0.85 * box[0], n_probes)
    positions = np.column_stack(
        [
            np.concatenate([[0.0], probe_x]),
            np.zeros(n_probes + 1),
            np.zeros(n_probes + 1),
        ]
    )
    field = nf.profile(drive, nominal.channels, nominal.times_s, positions)
    bench = reservoir.run(drive, nominal.channels)

    return {
        "stable": nominal.stable,
        "capped_fraction": nominal.capped_fraction,
        "n_particles": nominal.n_particles,
        "relaxation_us": params.radius_m**2 / (2.0 * params.diffusion_m2_s()) * 1e6,
        "sample_us": DT_S * OBSERVE_EVERY * 1e6,
        "computational": profile.as_dict(),
        "neural_field": field.as_dict(),
        "benchmarks": bench.as_dict(),
        "assumptions": list(nominal.assumptions),
    }


def objective(system: NanoSystem) -> tuple[float, dict[str, float]]:
    """Maximise memory capacity, refusing to score an unstable trajectory."""

    result = characterise(system)
    comp = result["computational"]
    if not result["stable"]:
        # An unstable run is not a bad design, it is an invalid measurement.
        # Scoring it would let the optimiser climb into the region where the
        # integrator fails, which is exactly where the numbers look richest.
        return float("-inf"), {"memory_capacity": 0.0, "nonlinearity": 0.0}
    return float(comp["memory_capacity"]), {
        "memory_capacity": float(comp["memory_capacity"]),
        "nonlinearity": float(comp["nonlinearity"]),
        "effective_dimensionality": float(comp["effective_dimensionality"]),
        "fading_memory": float(comp["fading_memory"]),
        "narma10_r2": float(result["benchmarks"]["narma10_r2"]),
    }


def apply_design(system: NanoSystem, design: dict[str, float]) -> NanoSystem:
    return candidate(
        volume_fraction=design.get("volume_fraction", 0.30),
        amplitude_v=design.get("amplitude_v", 0.5),
        radius_m=design.get("radius_nm", 25.0) * 1e-9,
        molarity=10.0 ** design.get("log10_molarity", -5.0),
    )


def main() -> int:
    started = time.perf_counter()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"schema": "franklin_nano.mvp.v1"}

    print("== ladder capabilities")
    caps = capabilities()
    report["capabilities"] = caps
    for row in caps:
        mark = "wired  " if row["status"] == "wired" else "MISSING"
        print(f"  L{row['level']} {mark} {row['backend']}")
    print(f"  instruments: {instrument_summary()}")

    print("\n== how the ladder answers each question")
    ladder = default_ladder()
    base = candidate()
    plans = []
    for observable, tol in [
        ("memory_capacity", 0.10),
        ("rc_time_constant_s", 0.30),
        ("band_gap", 0.05),
    ]:
        plan = ladder.plan(base, Question(observable=observable, tolerance=tol,
                                          budget_seconds=600))
        plans.append(plan.as_dict())
        print(f"  {observable:20s} {plan.describe()}")
    report["plans"] = plans

    print("\n== baseline characterisation")
    baseline = characterise(base)
    report["baseline"] = baseline
    comp = baseline["computational"]
    print(f"  particles {baseline['n_particles']}, "
          f"relaxation {baseline['relaxation_us']:.1f} us, "
          f"sample {baseline['sample_us']:.1f} us")
    print(f"  stable={baseline['stable']} capped={baseline['capped_fraction']:.4f}")
    print(f"  MC {comp['memory_capacity']:.3f}  NL {comp['nonlinearity']:.3f}  "
          f"dim {comp['effective_dimensionality']:.2f}  "
          f"FM {comp['fading_memory']:.3f}")
    print(f"  reservoir verdict: {comp['verdict']}")
    print(f"  neural field:      {baseline['neural_field']['verdict']}")
    print(f"  benchmarks:        {baseline['benchmarks']['verdict']}")

    print("\n== design-space search")
    space = DesignSpace(
        bounds={
            "volume_fraction": (0.10, 0.45),
            "amplitude_v": (0.05, 1.00),
            "radius_nm": (15.0, 60.0),
            "log10_molarity": (-6.0, -3.0),
        },
        apply=apply_design,
    )
    result = optimise(
        base,
        space,
        objective,
        baseline={
            "volume_fraction": 0.30,
            "amplitude_v": 0.5,
            "radius_nm": 25.0,
            "log10_molarity": -5.0,
        },
        expensive_budget=8,
        surrogate_candidates=400,
        verify_top=2,
        seed=3,
    )
    report["optimisation"] = result.as_dict()
    print(f"  baseline MC {result.baseline_score:.4f} -> best {result.best_score:.4f}")
    print(f"  improved={result.improved}  {result.best_design}")
    print(f"  evaluations: {result.evaluations_by_level}")

    print("\n== reality correction")
    hardware = HardwareBackend()
    ok, why = hardware.available()
    report["reality_correction"] = {
        "hardware_available": ok,
        "reason": why,
        "mvp_success_criterion_met": False,
        "note": (
            "the criterion requires an experimental improvement; with no "
            "instrument attached the loop has nothing to correct against"
        ),
    }
    print(f"  hardware: {'available' if ok else 'unavailable'} - {why}")
    print("  MVP success criterion: NOT met (requires a physical experiment)")

    experiment = Experiment(
        name="colloidal-reservoir-baseline",
        system=base,
        waveform=Waveform(kind="uniform_random", amplitude_v=0.5, samples=SAMPLES),
        measurement_channels=[f"probe_{i}" for i in range(6)],
        analysis="reservoir_battery",
    )
    record = run_experiment(experiment, SimulationBackend())
    report["experiment"] = {
        **experiment.as_dict(),
        "provenance": record.provenance.value,
        "wall_clock_s": round(record.wall_clock_s, 2),
    }
    print(f"  same Experiment ran on {record.source} "
          f"-> provenance '{record.provenance.value}'")

    report["wall_clock_s"] = round(time.perf_counter() - started, 1)
    path = OUTPUT_DIR / "mvp_colloidal_reservoir.json"
    path.write_text(json.dumps(report, indent=2, default=str))
    print(f"\nwrote {path} ({report['wall_clock_s']} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
