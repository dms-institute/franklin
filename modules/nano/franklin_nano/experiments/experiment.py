"""One experiment, executable against simulation or against hardware.

Section 8's requirement, and the reason it matters: an experiment that has to
be rewritten to move from simulation to the bench is an experiment whose
simulated and measured results are not comparable, which makes the whole
reality-correction loop unfalsifiable. So the Experiment record describes the
protocol — material, conditions, waveform, channels, duration, analysis — and
a Backend supplies the numbers.

The two backends differ in exactly one respect that the rest of the module
cares about: the provenance stamped on what comes back. Simulation returns
``simulated``, hardware returns ``measured``, and no code path can produce the
second without an instrument having been read.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from ..core.provenance import Provenance
from ..core.system import NanoSystem


@dataclass(slots=True)
class Waveform:
    """The stimulus, defined so the same object can drive a DAC or a solver."""

    kind: str  # "uniform_random" | "sine" | "chirp" | "step" | "explicit"
    amplitude_v: float = 0.2
    samples: int = 400
    sample_rate_hz: float = 125000.0
    frequency_hz: float = 1000.0
    seed: int = 0
    explicit: np.ndarray | None = None

    def render(self) -> np.ndarray:
        if self.kind == "explicit":
            if self.explicit is None:
                raise ValueError("explicit waveform with no samples")
            return np.asarray(self.explicit, dtype=float)
        t = np.arange(self.samples) / self.sample_rate_hz
        if self.kind == "uniform_random":
            rng = np.random.default_rng(self.seed)
            return rng.uniform(-self.amplitude_v, self.amplitude_v, self.samples)
        if self.kind == "sine":
            return self.amplitude_v * np.sin(2 * np.pi * self.frequency_hz * t)
        if self.kind == "chirp":
            sweep = self.frequency_hz * (1.0 + 4.0 * t / max(t[-1], 1e-12))
            return self.amplitude_v * np.sin(2 * np.pi * sweep * t)
        if self.kind == "step":
            out = np.zeros(self.samples)
            out[self.samples // 2 :] = self.amplitude_v
            return out
        raise ValueError(f"unknown waveform kind {self.kind!r}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "amplitude_v": self.amplitude_v,
            "samples": self.samples,
            "sample_rate_hz": self.sample_rate_hz,
            "frequency_hz": self.frequency_hz,
            "seed": self.seed,
        }


@dataclass(slots=True)
class Experiment:
    """A protocol. Says what to do, not how to compute it."""

    name: str
    system: NanoSystem
    waveform: Waveform
    measurement_channels: list[str] = field(default_factory=list)
    duration_s: float = 0.0
    analysis: str = "reservoir_battery"
    #: Repeats needed by the analysis. The reservoir battery needs three.
    repeats: int = 3
    notes: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "system": self.system.name,
            "system_digest": self.system.digest(),
            "waveform": self.waveform.as_dict(),
            "measurement_channels": list(self.measurement_channels),
            "duration_s": self.duration_s,
            "analysis": self.analysis,
            "repeats": self.repeats,
            "notes": self.notes,
        }


@dataclass(slots=True)
class Record:
    """What came back, and from where."""

    experiment: str
    drive_v: np.ndarray
    channels: np.ndarray
    times_s: np.ndarray
    provenance: Provenance
    source: str
    #: Extra trajectories the analysis needs, keyed by role.
    companions: dict[str, np.ndarray] = field(default_factory=dict)
    conductance_s: np.ndarray | None = None
    wall_clock_s: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_empirical(self) -> bool:
        return self.provenance is Provenance.MEASURED


class ExperimentBackend(Protocol):
    """Something that can execute an Experiment."""

    name: str

    def provenance(self) -> Provenance: ...

    def available(self) -> tuple[bool, str]: ...

    def execute(self, experiment: Experiment) -> Record: ...


class SimulationBackend:
    """Runs the experiment on the particle level."""

    name = "simulation:particle"

    def provenance(self) -> Provenance:
        return Provenance.SIMULATED

    def available(self) -> tuple[bool, str]:
        return True, ""

    def execute(self, experiment: Experiment) -> Record:
        from ..simulation.particle.brownian import simulate

        drive = experiment.waveform.render()
        started = time.perf_counter()
        nominal = simulate(experiment.system, drive_waveform=drive, seed=0)
        companions: dict[str, np.ndarray] = {}
        if experiment.repeats >= 2:
            companions["perturbed"] = simulate(
                experiment.system, drive_waveform=drive, seed=0, init_seed=1000
            ).channels
        if experiment.repeats >= 3:
            rng = np.random.default_rng(experiment.waveform.seed + 1)
            contrast_drive = rng.uniform(
                -experiment.waveform.amplitude_v,
                experiment.waveform.amplitude_v,
                len(drive),
            )
            companions["contrast"] = simulate(
                experiment.system, drive_waveform=contrast_drive, seed=0
            ).channels
        return Record(
            experiment=experiment.name,
            drive_v=drive,
            channels=nominal.channels,
            times_s=nominal.times_s,
            conductance_s=nominal.conductance_s,
            provenance=Provenance.SIMULATED,
            source=self.name,
            companions=companions,
            wall_clock_s=time.perf_counter() - started,
            metadata={
                "n_particles": nominal.n_particles,
                "assumptions": list(nominal.assumptions),
            },
        )


class HardwareBackend:
    """Runs the experiment on lab instruments through the adapter layer.

    Unavailable in this checkout, and it says so rather than emulating. The
    entire value of this module's loop rests on measured data being measured;
    a hardware backend that fell back to the simulator when no DAQ was present
    would make every agreement between prediction and "experiment" a tautology.
    """

    name = "hardware:daq"

    def __init__(self, instruments: Any | None = None) -> None:
        self._instruments = instruments

    def provenance(self) -> Provenance:
        return Provenance.MEASURED

    def available(self) -> tuple[bool, str]:
        if self._instruments is None:
            from ..hardware.instruments import discover

            found = discover()
            wired = [row for row in found if row["status"] == "wired"]
            if not wired:
                return False, (
                    "no laboratory instruments detected; "
                    f"{len(found)} adapter(s) declared, none wired"
                )
            self._instruments = wired
        return True, ""

    def execute(self, experiment: Experiment) -> Record:
        ok, why = self.available()
        if not ok:
            raise RuntimeError(f"{self.name} cannot execute: {why}")
        raise NotImplementedError(
            "instrument adapters are declared but no capture path is implemented"
        )


def run(experiment: Experiment, backend: ExperimentBackend) -> Record:
    """Execute an experiment, refusing rather than substituting."""

    ok, why = backend.available()
    if not ok:
        raise RuntimeError(f"{backend.name} unavailable: {why}")
    return backend.execute(experiment)
