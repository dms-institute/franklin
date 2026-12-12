"""Level 2 — particle / mesoscale Brownian dynamics of a colloidal medium.

This is the rung the computational-matter work actually stands on, so unlike
Levels 0 and 1 it is implemented here rather than adapted.

The model
---------
Overdamped Langevin motion of ``N`` charged colloids in a viscous medium::

    dr = (D / kT) F dt + sqrt(2 D dt) * xi,   D = kT / (6 pi eta a)

with ``F`` the sum of a screened electrostatic repulsion between particles
(Yukawa, decaying over the Debye length), a short-range attraction that lets
aggregates form at all, a soft wall in z, and an electrophoretic drift from the
applied electrode voltage.

Electrical read-out treats the suspension as a resistor network: every pair
within a cutoff carries a bond conductance

    g_ij = g_ion * (2a / d_ij) + g_tunnel * exp(-(d_ij - 2a) / lambda_t)

and the network Laplacian is solved for the current drawn at the drive
electrode. The exponential term is what makes the medium computationally
interesting: conductance depends on configuration far more sharply than
configuration depends on input, so the material supplies the nonlinearity while
the particles' slow rearrangement supplies the memory.

What this model is
------------------
An *effective* mesoscale model with a stated functional form, not a derivation
from first principles. ``g_ion``, ``g_tunnel`` and ``lambda_t`` are lumped
coefficients standing in for double-layer overlap, ionic screening and
particle-mediated conduction. That is deliberate and it is the point: those
coefficients are exactly what the system-identification stage fits against real
measurements, and the reality-correction loop is what turns them from plausible
into calibrated. Values produced here are labelled ``simulated`` and carry an
uncertainty; nothing in this file may be reported as measured.

Measured operating window
-------------------------
As parameterised, this medium does **not** work as a reservoir, and the two
failure modes bracket the parameter space rather than leaving a usable region
between them. Recorded so it is not re-derived:

* **Short sample intervals** (~1.6 us). The integrator is stable, the medium
  contracts — fading memory 0.48 to 0.68 — and input influence rises smoothly
  with drive amplitude (divergence 0.003, 0.017, 0.064, 0.441 at 0.05, 0.1,
  0.2, 0.5 V). But the drive accounts for only a few per cent of state
  variance, so there is almost nothing for a readout to recover.
* **Long sample intervals** (12.8 to 51 us). Coupling is strong and two
  different drives decorrelate completely (divergence ~1.0). Nothing is
  retained.

Matching the sample interval to structural relaxation is the obvious remedy and
it does not work: memory capacity measured 0.041, 0.070 and 0.038 at relaxation
ratios of 22, 5.6 and 2.8. Four other hypotheses were tested and refuted —
drive timescale, electrode-polarisation leak, density regime and dipolar
chaining — each documented at the code it changed.

Anything that claims to have fixed this should be checked against
``capped_fraction`` first. The single most misleading result in this model's
development came from an unstable integrator: at 5 V the dipolar term produced
a 176 nm displacement per step against a 120 nm mean spacing, and the resulting
numerical noise looked exactly like rich chaotic dynamics.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from ...core.provenance import Quantity, simulated
from ...core.question import Question
from ...core.system import NanoSystem
from ..ladder import Level

#: Boltzmann constant, J/K. Vacuum permittivity, F/m.
K_B = 1.380649e-23
EPS_0 = 8.8541878128e-12

PARTICLE_OBSERVABLES = frozenset(
    {
        "state_trajectory",
        # Characterising a reservoir needs more than one record: fading memory
        # compares two initial conditions and separability compares two inputs.
        # Producing them here, in one run, is what makes the planner's cost
        # estimate honest — the alternative was a battery that silently
        # reported zero for both because it was only ever handed one trajectory.
        "perturbed_trajectory",
        "contrast_trajectory",
        "mean_conductance_s",
        "aggregation_index",
        "percolation_fraction",
    }
)


@dataclass(slots=True)
class ParticleParameters:
    """Everything the integrator needs, resolved from a NanoSystem."""

    n_particles: int
    radius_m: float
    temperature_k: float
    viscosity_pa_s: float
    debye_length_m: float
    repulsion_kt: float
    attraction_kt: float
    mobility_m2_vs: float
    g_ion_s: float
    g_tunnel_s: float
    tunnel_decay_m: float
    box_m: tuple[float, float, float]
    relative_permittivity: float = 78.4
    #: Clausius-Mossotti factor (eps_p - eps_m) / (eps_p + 2 eps_m). Tends to 1
    #: for a conductor in a dielectric, which is the gold-in-water case.
    clausius_mossotti: float = 1.0

    def diffusion_m2_s(self) -> float:
        return (K_B * self.temperature_k) / (
            6.0 * math.pi * self.viscosity_pa_s * self.radius_m
        )


def _q(system: NanoSystem, key: str, default: float, unit: str) -> float:
    """Read a declared quantity, falling back to a stated default.

    The fallback is not silent: callers get it back in the result's
    ``assumptions`` list, so a run that leaned on a default rather than on a
    declared property can be told apart from one that did not.
    """

    found = system.conditions.get(key)
    if isinstance(found, Quantity):
        return float(found.value)
    for species in system.species:
        candidate = species.properties.get(key)
        if isinstance(candidate, Quantity):
            return float(candidate.value)
    candidate = system.medium.properties.get(key)
    if isinstance(candidate, Quantity):
        return float(candidate.value)
    return default


def resolve_parameters(system: NanoSystem) -> tuple[ParticleParameters, list[str]]:
    """Turn a declared system into integrator parameters."""

    assumptions: list[str] = []

    def get(key: str, default: float, unit: str) -> float:
        value = _q(system, key, default, unit)
        if value == default and not _declared(system, key):
            assumptions.append(f"{key}={default} {unit} (default, not declared)")
        return value

    radius = get("particle_radius_m", 5.0e-8, "m")
    temperature = get("temperature_k", 298.0, "K")
    viscosity = get("viscosity_pa_s", 1.0e-3, "Pa.s")
    debye = get("debye_length_m", 2.0e-8, "m")
    repulsion = get("repulsion_kt", 12.0, "kT")
    attraction = get("attraction_kt", 2.5, "kT")
    mobility = get("electrophoretic_mobility_m2_vs", 1.4e-8, "m^2/(V.s)")
    g_ion = get("g_ion_s", 4.0e-8, "S")
    g_tunnel = get("g_tunnel_s", 2.0e-6, "S")
    tunnel_decay = get("tunnel_decay_m", 2.0e-8, "m")
    permittivity = get("relative_permittivity", 78.4, "dimensionless")
    clausius = get("clausius_mossotti", 1.0, "dimensionless")

    box = system.geometry.extent_m
    volume = box[0] * box[1] * box[2]
    fraction = 0.02
    if system.concentrations:
        total = sum(float(v.value) for v in system.concentrations.values())
        if total > 0.0:
            fraction = total
    particle_volume = (4.0 / 3.0) * math.pi * radius**3
    n_particles = max(8, int(round(fraction * volume / particle_volume)))

    return (
        ParticleParameters(
            n_particles=n_particles,
            radius_m=radius,
            temperature_k=temperature,
            viscosity_pa_s=viscosity,
            debye_length_m=debye,
            repulsion_kt=repulsion,
            attraction_kt=attraction,
            mobility_m2_vs=mobility,
            g_ion_s=g_ion,
            g_tunnel_s=g_tunnel,
            tunnel_decay_m=tunnel_decay,
            box_m=box,
            relative_permittivity=permittivity,
            clausius_mossotti=clausius,
        ),
        assumptions,
    )


def _declared(system: NanoSystem, key: str) -> bool:
    if key in system.conditions:
        return True
    if key in system.medium.properties:
        return True
    return any(key in s.properties for s in system.species)


def _pair_forces(
    positions: np.ndarray,
    params: ParticleParameters,
    cutoff: float,
    field_v_m: float = 0.0,
) -> np.ndarray:
    """Screened repulsion, short-range attraction, and induced-dipole coupling.

    Vectorised over all pairs. At the particle counts this level runs
    (tens to a few hundred) the full N^2 form beats a neighbour list, and it
    has no cell-crossing bugs to get wrong.

    The dipolar term is the mechanism that makes this medium compute, and it
    was missing from the first version. Under an applied field a polarisable
    particle acquires an induced dipole ``p = 4*pi*eps_m*a^3*beta*E``; two such
    dipoles attract head-to-tail along the field and repel side-by-side, so the
    suspension assembles into chains whose extent tracks the drive. Three
    consequences, all of them wanted:

    * the structure depends on the input, which is where memory comes from;
    * ``p`` scales with ``E``, so the interaction energy scales with ``V^2`` —
      the medium's response to its drive is quadratic before any readout
      nonlinearity is considered;
    * the field organises the suspension, so two different starting
      configurations converge, which is the echo-state property. Without this
      term two dense random packings simply stayed different forever, and the
      measured fading memory was negative for every regime swept.
    """

    delta = positions[:, None, :] - positions[None, :, :]
    # Minimum image in x and y; z is walled, so no wrap there.
    for axis in (0, 1):
        span = params.box_m[axis]
        delta[:, :, axis] -= span * np.rint(delta[:, :, axis] / span)

    distance = np.sqrt(np.sum(delta * delta, axis=-1))
    np.fill_diagonal(distance, np.inf)

    contact = 2.0 * params.radius_m
    kt = K_B * params.temperature_k
    gap = distance - contact

    # Yukawa repulsion: magnitude falls off over the Debye length.
    repulsion = (
        params.repulsion_kt
        * kt
        / params.debye_length_m
        * np.exp(-np.clip(gap, 0.0, None) / params.debye_length_m)
    )
    # Attraction over a fixed short range, so aggregates are possible but the
    # suspension does not collapse irreversibly.
    attraction_range = 0.35 * contact
    attraction = (
        params.attraction_kt
        * kt
        / attraction_range
        * np.exp(-np.clip(gap, 0.0, None) / attraction_range)
    )
    # Hard core: anything inside contact gets pushed out strongly.
    overlap = np.clip(contact - distance, 0.0, None)
    core = 50.0 * kt / contact * (overlap / contact)

    magnitude = repulsion - attraction + core
    magnitude[distance > cutoff] = 0.0
    np.fill_diagonal(magnitude, 0.0)

    unit = delta / np.where(distance[:, :, None] == 0.0, 1.0, distance[:, :, None])
    force = np.sum(magnitude[:, :, None] * unit, axis=1)

    if field_v_m != 0.0:
        # Induced dipole moment, and the pair energy
        #   U = C (r^2 - 3 dx^2) / r^5,   C = p^2 / (4 pi eps_m)
        # written in Cartesian form so the gradient vectorises directly. The
        # field lies along x, which is the electrode axis.
        eps_m = params.relative_permittivity * EPS_0
        moment = (
            4.0
            * math.pi
            * eps_m
            * params.radius_m**3
            * params.clausius_mossotti
            * field_v_m
        )
        coefficient = moment**2 / (4.0 * math.pi * eps_m)
        safe = np.where(np.isinf(distance), 1.0, distance)
        safe = np.maximum(safe, contact)
        dx = delta[:, :, 0]
        s = safe**2 - 3.0 * dx**2
        inv5 = safe**-5.0
        inv7 = safe**-7.0
        gradient = np.empty_like(delta)
        gradient[:, :, 0] = coefficient * (-4.0 * dx * inv5 - 5.0 * s * dx * inv7)
        gradient[:, :, 1] = coefficient * (
            2.0 * delta[:, :, 1] * inv5 - 5.0 * s * delta[:, :, 1] * inv7
        )
        gradient[:, :, 2] = coefficient * (
            2.0 * delta[:, :, 2] * inv5 - 5.0 * s * delta[:, :, 2] * inv7
        )
        beyond = (distance > cutoff) | np.isinf(distance)
        gradient[beyond] = 0.0
        force = force - np.sum(gradient, axis=1)

    return force


def _network_readout(
    positions: np.ndarray,
    params: ParticleParameters,
    drive_x: float,
    sense_x: float,
    probes_xyz: np.ndarray,
) -> tuple[float, np.ndarray]:
    """Solve the resistor network and read the current drawn at each electrode.

    Particles are nodes. The drive electrode is held at 1 V; the ground plane
    and *every probe* sit at 0 V, and what each probe reports is the current it
    draws. That is how these devices are actually measured — each electrode at
    the virtual ground of a transimpedance amplifier — and it is also the only
    version that yields a usable state.

    The first implementation had probes report the node potential instead.
    Every probe then rode the same smooth drive-to-ground ramp, so seven
    channels carried one signal and the measured effective dimensionality sat
    at 1.30 across a twentyfold sweep in volume fraction. A quantity that will
    not move when the physics moves is an artefact of the measurement, not a
    property of the material. Probe *currents* are local, because the coupling
    decays exponentially with distance: each electrode sees the network in its
    own neighbourhood and the channels genuinely differ.
    """

    n = positions.shape[0]
    delta = positions[:, None, :] - positions[None, :, :]
    for axis in (0, 1):
        span = params.box_m[axis]
        delta[:, :, axis] -= span * np.rint(delta[:, :, axis] / span)
    distance = np.sqrt(np.sum(delta * delta, axis=-1))
    np.fill_diagonal(distance, np.inf)

    contact = 2.0 * params.radius_m
    gap = np.clip(distance - contact, 0.0, None)
    bond = params.g_ion_s * (contact / np.maximum(distance, contact)) + (
        params.g_tunnel_s * np.exp(-gap / params.tunnel_decay_m)
    )
    bond[distance > 8.0 * contact] = 0.0
    np.fill_diagonal(bond, 0.0)

    def couple(separation: np.ndarray) -> np.ndarray:
        return params.g_ion_s * (
            contact / np.maximum(separation, contact)
        ) + params.g_tunnel_s * np.exp(
            -np.clip(separation - params.radius_m, 0.0, None) / params.tunnel_decay_m
        )

    # The two driving planes couple by their x-distance; the probes are point
    # contacts on a wall and couple by full 3-D distance, which is what keeps
    # each one local to its own patch of the network.
    g_drive = couple(np.abs(positions[:, 0] - drive_x))
    g_ground = couple(np.abs(positions[:, 0] - sense_x))
    probe_separation = np.linalg.norm(
        positions[None, :, :] - probes_xyz[:, None, :], axis=-1
    )
    g_probe = couple(probe_separation)

    # Laplacian over the particle nodes. Every grounded electrode — the ground
    # plane and all the probes — adds to the diagonal; only the drive electrode
    # contributes a source term, because only it is held above zero.
    laplacian = -bond
    np.fill_diagonal(
        laplacian, bond.sum(axis=1) + g_drive + g_ground + g_probe.sum(axis=0)
    )
    # A direct electrode-to-electrode leak keeps the network solvable when the
    # suspension is too dilute to percolate, which is a real property of the
    # medium and not a numerical guard.
    leak = params.g_ion_s * contact / max(abs(drive_x - sense_x), contact)

    try:
        potential = np.linalg.solve(laplacian, g_drive)
    except np.linalg.LinAlgError:
        potential = np.linalg.lstsq(laplacian, g_drive, rcond=None)[0]

    current = float(np.sum(g_drive * (1.0 - potential))) + leak
    # Current into each probe: its coupling to every particle times that
    # particle's potential above the probe's own zero.
    probe_currents = g_probe @ potential
    return current, probe_currents


@dataclass(slots=True)
class ParticleResult:
    """A trajectory and what was read off it.

    ``channels`` is the reservoir state as an experiment would see it: shape
    ``(n_observations, n_probes + 1)``, column 0 the drive-electrode
    conductance and the rest the probe-array potentials. Everything downstream
    — reduced model, computational metrics, system identification — consumes
    this and nothing else, which is exactly why the same code path works
    against measured data.
    """

    times_s: np.ndarray
    conductance_s: np.ndarray
    channels: np.ndarray
    drive_v: np.ndarray
    positions_final: np.ndarray
    aggregation_index: float
    percolation_fraction: float
    assumptions: list[str]
    n_particles: int
    #: Fraction of integration steps whose displacement hit the stability cap.
    #: Anything above a per cent means the timestep is too large for the forces
    #: in play and the trajectory is not a solution of the stated dynamics.
    capped_fraction: float = 0.0
    stable: bool = True


def simulate(
    system: NanoSystem,
    *,
    drive_waveform: np.ndarray,
    dt_s: float = 2.0e-6,
    observe_every: int = 4,
    seed: int = 0,
    init_seed: int | None = None,
    n_probes: int = 6,
) -> ParticleResult:
    """Integrate the suspension under a drive waveform and read conductance.

    ``drive_waveform`` is the electrode voltage sampled every ``observe_every``
    steps — one input sample per observation, which is what makes the returned
    series usable directly as reservoir input/output pairs.

    ``seed`` drives the thermal noise; ``init_seed`` drives the starting
    configuration, and defaults to ``seed``. Separating them is what makes the
    echo-state property measurable: to ask whether the medium forgets where it
    started you must vary the start while holding the noise fixed. Varying both
    compares two unrelated realisations, which never converge and which
    reported a *negative* fading memory for a medium that was behaving
    perfectly reasonably.
    """

    params, assumptions = resolve_parameters(system)
    rng = np.random.default_rng(seed)
    init_rng = np.random.default_rng(seed if init_seed is None else init_seed)
    box = np.array(params.box_m, dtype=float)

    positions = init_rng.random((params.n_particles, 3)) * box
    diffusion = params.diffusion_m2_s()
    kt = K_B * params.temperature_k
    noise_scale = math.sqrt(2.0 * diffusion * dt_s)
    # Retained on the parameter record because a baseband protocol would need
    # it, but unused under the AC carrier this integrator applies.
    _ = params.mobility_m2_vs
    cutoff = 6.0 * params.radius_m

    drive_x = 0.0
    sense_x = float(box[0])
    span = max(sense_x - drive_x, 1e-12)

    # Drive architecture: an AC carrier, amplitude-modulated by the input.
    #
    # ``drive_waveform`` is the carrier *envelope*, not a baseband voltage. The
    # carrier is chosen above the cell's polarisation roll-off so the double
    # layer cannot screen it, and the particles respond to the cycle-averaged
    # E^2 through their induced dipoles. The carrier itself is not integrated:
    # at megahertz against a millisecond structural timescale, resolving it
    # would cost a thousand steps per sample to model a term whose only effect
    # is its mean square.
    #
    # Two earlier architectures failed here, and both failures pointed this way.
    # A baseband field drives electrophoretic translation, but rigidly
    # translating a statistically homogeneous suspension leaves its statistics
    # unchanged, so the probes see no input-dependent signal however hard it is
    # driven — measured memory capacity stayed at 0.01-0.11 across every
    # parameter swept. Adding electrode polarisation as a high-pass then
    # removed the sustained field that dipolar chaining needs, and made it
    # worse. Under an AC carrier the drift averages away, the structure is what
    # carries the input, and relaxation back toward the unstructured state is
    # the leak that makes the memory fade instead of integrate.
    #
    # The roll-off check closes the cross-scale loop: the frequency floor comes
    # from Level 3's RC time, so a continuum property constrains the Level 2
    # protocol rather than sitting beside it.
    from ..continuum.transport import impedance_spectrum

    _, rc_time_s = impedance_spectrum(system, np.array([1.0]))
    carrier_hz = _q(system, "carrier_frequency_hz", 1.0e6, "Hz")
    roll_off_hz = 1.0 / (2.0 * math.pi * max(rc_time_s, 1e-15))
    if carrier_hz < roll_off_hz:
        assumptions.append(
            f"carrier {carrier_hz:.3g} Hz is below the {roll_off_hz:.3g} Hz "
            "polarisation roll-off; the double layer will screen it"
        )

    n_obs = int(drive_waveform.shape[0])
    conductance = np.empty(n_obs, dtype=float)
    times = np.empty(n_obs, dtype=float)
    # Probes sit between the electrodes, not on them: a probe at the drive
    # plane reads the drive voltage back and tells you nothing about the medium.
    # They alternate across the cell in y as well as advancing in x, so no two
    # of them see the same neighbourhood — probes strung along one line would
    # reproduce the collinear-ramp problem in a different coordinate.
    probe_x = np.linspace(0.15 * box[0], 0.85 * box[0], n_probes)
    probe_y = np.where(np.arange(n_probes) % 2 == 0, 0.25, 0.75) * box[1]
    probe_z = np.full(n_probes, box[2])
    probes_xyz = np.column_stack([probe_x, probe_y, probe_z])
    probes = np.empty((n_obs, n_probes), dtype=float)

    # A step may not move a particle more than this. Set at a twentieth of a
    # radius: small against the scale over which the pair force changes, large
    # enough that it never binds on a well-posed run.
    max_step_m = 0.05 * params.radius_m
    capped_steps = 0
    total_steps = 0

    for index in range(n_obs):
        # Envelope is an amplitude, so it is non-negative by construction.
        amplitude = abs(float(drive_waveform[index]))
        field = amplitude / span
        for _ in range(observe_every):
            force = _pair_forces(positions, params, cutoff, field)
            drift = (diffusion / kt) * force * dt_s
            # No electrophoretic term: under an AC carrier the drift reverses
            # every half cycle and averages to zero over one sample.
            #
            # Stability cap. Overdamped Brownian dynamics with a steep pair
            # potential goes unstable when a step moves a particle further than
            # the distance over which the force changes: it lands inside a
            # neighbour, is thrown out harder, and the trajectory becomes
            # numerical noise that *looks* like rich chaotic dynamics.
            #
            # That is what was happening. At 5 V the dipolar term produced a
            # 176 nm displacement per step against a 120 nm mean spacing, and a
            # one-part-per-million change to a single input sample decorrelated
            # the state within ten samples. Every reservoir metric read as
            # near-zero memory, and no physical parameter changed anything,
            # because the dominant term was the integrator failing rather than
            # the material behaving.
            #
            # The cap bounds a step and, more importantly, *counts* how often
            # it binds. Silently clamping would trade a visible instability for
            # an invisible one; a run that needed the cap is reported unstable.
            magnitude = np.linalg.norm(drift, axis=1, keepdims=True)
            over = magnitude > max_step_m
            if np.any(over):
                capped_steps += int(np.count_nonzero(over))
                drift = np.where(over, drift * (max_step_m / magnitude), drift)
            total_steps += positions.shape[0]
            positions = positions + drift + noise_scale * rng.standard_normal(
                positions.shape
            )
            # Periodic in x and y, walls in z.
            positions[:, 0] %= box[0]
            positions[:, 1] %= box[1]
            positions[:, 2] = np.clip(positions[:, 2], 0.0, box[2])
        current, probe_values = _network_readout(
            positions, params, drive_x, sense_x, probes_xyz
        )
        conductance[index] = current
        probes[index] = probe_values
        times[index] = (index + 1) * observe_every * dt_s

    # Aggregation: mean number of neighbours within 1.5 contact diameters.
    delta = positions[:, None, :] - positions[None, :, :]
    for axis in (0, 1):
        delta[:, :, axis] -= box[axis] * np.rint(delta[:, :, axis] / box[axis])
    distance = np.sqrt(np.sum(delta * delta, axis=-1))
    np.fill_diagonal(distance, np.inf)
    contact = 2.0 * params.radius_m
    neighbours = (distance < 1.5 * contact).sum(axis=1)
    aggregation = float(neighbours.mean())

    # Percolation: fraction of particles in the largest connected cluster.
    percolation = _largest_cluster_fraction(distance < 2.0 * contact)

    channels = np.column_stack([conductance, probes])
    capped_fraction = capped_steps / max(total_steps, 1)
    stable = capped_fraction <= 0.01
    if not stable:
        assumptions.append(
            f"UNSTABLE: {capped_fraction:.1%} of steps hit the displacement cap; "
            f"dt={dt_s:.2e} s is too large for the forces at this drive "
            "amplitude, and this trajectory does not solve the stated dynamics"
        )

    return ParticleResult(
        times_s=times,
        conductance_s=conductance,
        channels=channels,
        drive_v=np.asarray(drive_waveform, dtype=float),
        positions_final=positions,
        aggregation_index=aggregation,
        percolation_fraction=percolation,
        assumptions=assumptions,
        n_particles=params.n_particles,
        capped_fraction=capped_fraction,
        stable=stable,
    )


def _largest_cluster_fraction(adjacency: np.ndarray) -> float:
    n = adjacency.shape[0]
    seen = np.zeros(n, dtype=bool)
    best = 0
    for start in range(n):
        if seen[start]:
            continue
        stack = [start]
        seen[start] = True
        size = 0
        while stack:
            node = stack.pop()
            size += 1
            for neighbour in np.nonzero(adjacency[node] & ~seen)[0]:
                seen[neighbour] = True
                stack.append(int(neighbour))
        best = max(best, size)
    return best / n if n else 0.0


class ParticleBackend:
    """Level 2 rung: mesoscale colloid dynamics with electrical read-out."""

    level = Level.PARTICLE
    name = "particle:brownian-colloid"

    def __init__(self, *, steps: int = 600, seed: int = 0) -> None:
        self._steps = steps
        self._seed = seed

    def produces(self) -> frozenset[str]:
        return PARTICLE_OBSERVABLES

    def requires(self) -> frozenset[str]:
        # Nothing mandatory. Atomistic parameters are consumed opportunistically
        # when present: making them required would render every plan
        # unsatisfiable without an MD engine, which would be a modelling
        # decision imposed by packaging rather than by physics.
        return frozenset()

    def availability(self) -> tuple[bool, str]:
        return True, ""

    def cost_seconds(self, system: NanoSystem, question: Question) -> float:
        params, _ = resolve_parameters(system)
        n = params.n_particles
        # Two terms, because the first draft had only the first and
        # under-predicted a real run twelve-fold. Pairwise forces are quadratic
        # in particle count and run every integration substep; the network
        # solve is *cubic* and runs once per observation, and above about fifty
        # particles it is the one that dominates.
        force_cost = 3.5e-8 * n**2 * self._steps * 4.0
        solve_cost = 2.2e-9 * n**3 * self._steps
        # Three trajectories per run: nominal, perturbed start, contrast drive.
        return max(0.05, (force_cost + solve_cost) * 3.0)

    def expected_sigma(self, system: NanoSystem, question: Question) -> float:
        # Sampling error falls as 1/sqrt(steps); the effective-model error does
        # not fall at all and is what floors this at a few per cent.
        params, _ = resolve_parameters(system)
        sampling = 1.0 / math.sqrt(max(self._steps, 1) * max(params.n_particles, 1))
        return float(math.hypot(sampling, 0.06))

    def run(
        self, system: NanoSystem, question: Question, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        amplitude = _q(system, "drive_amplitude_v", 0.5, "V")
        rng = np.random.default_rng(self._seed)
        waveform = inputs.get("drive_waveform")
        if waveform is None:
            waveform = rng.uniform(-amplitude, amplitude, size=self._steps)
        waveform = np.asarray(waveform, dtype=float)
        # A second realisation with the same statistics. Contrasting against a
        # drive with *different* statistics would measure the drive rather than
        # the medium's ability to keep two inputs apart.
        contrast = rng.uniform(-amplitude, amplitude, size=len(waveform))

        result = simulate(system, drive_waveform=waveform, seed=self._seed)
        # Same thermal noise, different starting configuration: the echo-state
        # test. Same start, different drive: the separability test.
        perturbed = simulate(
            system,
            drive_waveform=waveform,
            seed=self._seed,
            init_seed=self._seed + 1000,
        )
        contrasted = simulate(system, drive_waveform=contrast, seed=self._seed)

        sigma = self.expected_sigma(system, question)
        mean = float(result.conductance_s.mean())
        return {
            "state_trajectory": result,
            "perturbed_trajectory": perturbed,
            "contrast_trajectory": contrasted,
            "perturbed_channels": perturbed.channels,
            "contrast_channels": contrasted.channels,
            "drive_waveform": waveform,
            "mean_conductance_s": simulated(
                mean, "S", source=self.name, sigma=abs(mean) * sigma
            ),
            "aggregation_index": simulated(
                result.aggregation_index,
                "neighbours",
                source=self.name,
                sigma=result.aggregation_index * sigma,
            ),
            "percolation_fraction": simulated(
                result.percolation_fraction,
                "fraction",
                source=self.name,
                sigma=result.percolation_fraction * sigma,
            ),
        }
