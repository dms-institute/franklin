"""The neural-interface abstraction (section 13).

Two implementations, and the difference between them is the whole design.

:class:`SimulatedPopulation` is a Wilson-Cowan excitatory/inhibitory pair
coupled bidirectionally to a substrate. It exists so the estimators in
``coupling.py`` can be developed and validated against a system whose coupling
strength is *known*, including the null case. That is not a placeholder for the
real thing; it is the only way to find out whether an estimator detects
coupling that was actually planted, and it stays useful afterwards.

:class:`TissueInterface` is declared and permanently unavailable in this
module. It is registered so that a caller asking "can I run this protocol
against tissue" gets a truthful no naming what is missing, in the same way the
DFT and MD rungs answer. Franklin Nano does not contain, and will not contain,
a path that emits stimulation into living tissue:

* the module operates under Franklin's harness invariants, which exclude
  hazardous biological workflows and hardware actuation;
* driving neural tissue is the operative act of a regulated investigational
  device (IDE/IRB for humans, IACUC for animals), and a software adapter is
  not a substitute for that pathway.

Anyone with those approvals implements one adapter against this interface. The
analysis, the protocol, and the estimators above it will already have been
exercised end to end — which is the useful thing this module can honestly
contribute to that work.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np


class NeuralInterface(Protocol):
    """A dynamical system that can be read from and written to."""

    name: str

    def available(self) -> tuple[bool, str]: ...

    def channels(self) -> int: ...

    def step(self, stimulus: np.ndarray) -> np.ndarray:
        """Advance one sample under ``stimulus``; return the observed state."""


@dataclass(slots=True)
class SimulatedPopulation:
    """Wilson-Cowan excitatory/inhibitory pair with a settable input gain.

    ``coupling_gain`` is the ground truth the estimators are scored against: at
    zero the population ignores its stimulus entirely, so any influence an
    estimator reports is a false positive.
    """

    name: str = "simulated:wilson-cowan"
    coupling_gain: float = 1.0
    dt: float = 0.01
    tau_e: float = 0.02
    tau_i: float = 0.04
    w_ee: float = 12.0
    w_ei: float = 10.0
    w_ie: float = 12.0
    w_ii: float = 3.0
    noise: float = 0.02
    seed: int = 0
    _state: np.ndarray = field(default_factory=lambda: np.array([0.1, 0.1]))
    _rng: Any = None

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng(self.seed)

    def available(self) -> tuple[bool, str]:
        return True, ""

    def channels(self) -> int:
        return 2

    @staticmethod
    def _sigmoid(x: np.ndarray | float) -> np.ndarray | float:
        return 1.0 / (1.0 + np.exp(-x))

    def step(self, stimulus: np.ndarray) -> np.ndarray:
        drive = float(np.mean(np.atleast_1d(stimulus))) * self.coupling_gain
        e, i = float(self._state[0]), float(self._state[1])
        de = (-e + self._sigmoid(self.w_ee * e - self.w_ei * i + drive - 2.0)) / self.tau_e
        di = (-i + self._sigmoid(self.w_ie * e - self.w_ii * i - 3.0)) / self.tau_i
        noise = self._rng.normal(0.0, self.noise, 2)
        self._state = np.clip(
            self._state + self.dt * np.array([de, di]) + noise * np.sqrt(self.dt),
            0.0,
            1.0,
        )
        return self._state.copy()


@dataclass(slots=True)
class TissueInterface:
    """Declared, permanently unavailable. See the module docstring."""

    name: str = "tissue:not-implemented"

    def available(self) -> tuple[bool, str]:
        return False, (
            "Franklin Nano does not implement a stimulation path into living "
            "neural tissue. This is a deliberate boundary, not a missing "
            "driver: the module operates under harness invariants excluding "
            "hazardous biological workflows and hardware actuation, and "
            "driving tissue is the operative act of a regulated investigational "
            "device requiring IDE/IRB or IACUC approval. Implement an adapter "
            "against NeuralInterface under those approvals."
        )

    def channels(self) -> int:
        return 0

    def step(self, stimulus: np.ndarray) -> np.ndarray:
        ok, why = self.available()
        raise NotImplementedError(why)


def bidirectional_session(
    substrate_step,
    population: NeuralInterface,
    *,
    samples: int = 600,
    substrate_gain: float = 1.0,
    seed: int = 0,
) -> dict[str, np.ndarray]:
    """Run a closed loop: each system's output stimulates the other.

    ``substrate_step`` takes the population's state and returns the substrate's.
    Returns both trajectories so the coupling estimators can be run over them.
    """

    ok, why = population.available()
    if not ok:
        raise RuntimeError(f"{population.name} unavailable: {why}")

    rng = np.random.default_rng(seed)
    population_trace = []
    substrate_trace = []
    substrate_state = np.zeros(1)
    for _ in range(samples):
        neural = population.step(substrate_state * substrate_gain)
        substrate_state = np.atleast_1d(
            substrate_step(neural + rng.normal(0.0, 1e-3, neural.shape))
        )
        population_trace.append(neural)
        substrate_trace.append(substrate_state)
    return {
        "population": np.array(population_trace),
        "substrate": np.array(substrate_trace),
    }
