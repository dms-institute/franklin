"""Reduced-order airflow, battery thermodynamics, and DC harness models."""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..core.primitives import content_hash
from ..harness_gate import gated
from .electrical import AWG_TABLE, copper_wire_resistance_ohm
from .thermal import COPPER_ALPHA_PER_K, REFERENCE_RESISTANCE_C

Positive = Annotated[float, Field(gt=0)]
Nonnegative = Annotated[float, Field(ge=0)]
Fraction = Annotated[float, Field(ge=0, le=1)]
TemperatureC = Annotated[float, Field(ge=-273.15)]
Label = Annotated[str, Field(min_length=1)]


class ClassicalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class FanPoint(ClassicalInput):
    flow_m3_s: Nonnegative
    pressure_pa: Nonnegative
    input_power_w: Nonnegative


class FanCurve(ClassicalInput):
    source: Label
    points: Annotated[tuple[FanPoint, ...], Field(min_length=2)]

    @model_validator(mode="after")
    def check_curve(self) -> FanCurve:
        if self.points[0].flow_m3_s != 0 or self.points[-1].pressure_pa != 0:
            raise ValueError("fan curve must span shutoff to free delivery")
        for a, b in pairwise(self.points):
            if a.flow_m3_s >= b.flow_m3_s or a.pressure_pa <= b.pressure_pa:
                raise ValueError("fan flow must increase and fan pressure must decrease")
        if any(p.input_power_w < p.flow_m3_s * p.pressure_pa for p in self.points):
            raise ValueError("fan electrical power must cover air power")
        return self


class AirPath(ClassicalInput):
    source: Label
    duct_loss_pa_s2_per_m6: Nonnegative
    filter_loss_pa_s2_per_m6: Nonnegative
    inlet_loss_pa_s2_per_m6: Positive
    leak_loss_pa_s2_per_m6: Positive | None = None


@gated("classical.solve_airflow")
def solve_airflow(fan: FanCurve, path: AirPath) -> dict:
    """Balance a fixed-speed fan with common series losses and parallel inlets."""
    inlet_conductance = 1 / math.sqrt(path.inlet_loss_pa_s2_per_m6)
    leak_conductance = (
        0 if path.leak_loss_pa_s2_per_m6 is None else 1 / math.sqrt(path.leak_loss_pa_s2_per_m6)
    )
    total_conductance = inlet_conductance + leak_conductance
    inlet_loss = (1 / total_conductance) ** 2
    system_loss = inlet_loss + path.duct_loss_pa_s2_per_m6 + path.filter_loss_pa_s2_per_m6

    # Solve the intersection analytically within the fan curve's linear segment.
    left, right = next(
        (a, b) for a, b in pairwise(fan.points) if system_loss * b.flow_m3_s**2 >= b.pressure_pa
    )
    slope = (left.pressure_pa - right.pressure_pa) / (right.flow_m3_s - left.flow_m3_s)
    intercept = left.pressure_pa + slope * left.flow_m3_s
    flow = 2 * intercept / (slope + math.sqrt(slope**2 + 4 * system_loss * intercept))
    mix = (flow - left.flow_m3_s) / (right.flow_m3_s - left.flow_m3_s)
    power = left.input_power_w + mix * (right.input_power_w - left.input_power_w)
    pressure = system_loss * flow**2
    if power < pressure * flow and not math.isclose(power, pressure * flow):
        raise ValueError("interpolated fan input power is below the operating air power")
    return {
        "schema": "franklin.classical.airflow.v1",
        "evidence": "computed",
        "physical_validation": False,
        "flow_m3_s": flow,
        "useful_inlet_flow_m3_s": flow * inlet_conductance / total_conductance,
        "leak_flow_m3_s": flow * leak_conductance / total_conductance,
        "suction_pa": inlet_loss * flow**2,
        "fan_pressure_pa": pressure,
        "fan_input_power_w": power,
        "source": {"fan": fan.source, "air_path": path.source},
    }


def _advance_temperature_c(
    temperature_c: float,
    ambient_c: float,
    heat_w: float,
    duration_s: float,
    heat_capacity_j_k: float,
    heat_loss_w_k: float,
) -> float:
    """Integrate one temperature node with constant heat during the step."""
    transfer = (heat_loss_w_k / heat_capacity_j_k) * duration_s
    fraction = -math.expm1(-transfer)
    heating_s = duration_s if transfer == 0 else duration_s * (fraction / transfer)
    return (
        temperature_c
        + (ambient_c - temperature_c) * fraction
        + (heat_w / heat_capacity_j_k * heating_s)
    )


class VoltagePoint(ClassicalInput):
    soc: Fraction
    open_circuit_v: Positive


class BatteryPack(ClassicalInput):
    source: Label
    voltage_curve: Annotated[tuple[VoltagePoint, ...], Field(min_length=2)]
    capacity_ah: Positive
    resistance_ohm: Positive
    cutoff_v: Positive
    heat_capacity_j_k: Positive
    heat_loss_w_k: Nonnegative

    @model_validator(mode="after")
    def check_curve(self) -> BatteryPack:
        if self.voltage_curve[0].soc != 0 or self.voltage_curve[-1].soc != 1:
            raise ValueError("battery voltage curve must span SOC 0 to 1")
        for a, b in pairwise(self.voltage_curve):
            if a.soc >= b.soc or a.open_circuit_v > b.open_circuit_v:
                raise ValueError("battery SOC must increase and voltage must be nondecreasing")
        return self

    def open_circuit_voltage(self, soc: float) -> float:
        if not 0 <= soc <= 1:
            raise ValueError("SOC must be between 0 and 1")
        for left, right in pairwise(self.voltage_curve):
            if soc <= right.soc:
                mix = (soc - left.soc) / (right.soc - left.soc)
                return left.open_circuit_v + mix * (right.open_circuit_v - left.open_circuit_v)
        raise ValueError("SOC exceeds the declared battery curve")

    def temperature_after(
        self,
        temperature_c: float,
        ambient_c: float,
        heat_w: float,
        duration_s: float,
    ) -> float:
        return _advance_temperature_c(
            temperature_c,
            ambient_c,
            heat_w,
            duration_s,
            self.heat_capacity_j_k,
            self.heat_loss_w_k,
        )


class WireThermal(ClassicalInput):
    source: Label
    initial_temperature_c: TemperatureC
    heat_capacity_j_k: Positive
    heat_loss_w_k: Nonnegative


class WireLoop(ClassicalInput):
    source: Label
    loop_length_m: Positive
    awg: int
    parallel_conductors: Annotated[int, Field(ge=1)] = 1
    magnetic_probe_distance_m: Positive | None = None
    thermal: WireThermal | None = None

    @model_validator(mode="after")
    def check_gauge(self) -> WireLoop:
        if self.awg not in AWG_TABLE:
            raise ValueError(f"unsupported AWG {self.awg}")
        return self

    @property
    def resistance_ohm(self) -> float:
        return copper_wire_resistance_ohm(self.awg, self.loop_length_m, self.parallel_conductors)

    def resistance_at_temperature(self, temperature_c: float | None) -> float:
        if temperature_c is None:
            return self.resistance_ohm
        factor = 1 + COPPER_ALPHA_PER_K * (temperature_c - REFERENCE_RESISTANCE_C)
        if factor <= 0 or not math.isfinite(factor):
            raise ValueError("wire temperature is outside the copper resistance model")
        return self.resistance_ohm * factor


class LoadBranch(ClassicalInput):
    name: Label
    wire: WireLoop
    min_voltage_v: Positive


class CurrentLoad(LoadBranch):
    current_a: Nonnegative


def _branch_result(
    branch: LoadBranch,
    bus_v: float,
    current_a: float,
    temperature_c: float | None,
) -> dict:
    resistance = branch.wire.resistance_at_temperature(temperature_c)
    drop = current_a * resistance
    distance = branch.wire.magnetic_probe_distance_m
    # Ampère's law in air. The outgoing current is concentrated in a single
    # infinite filament. Return current, neighboring conductors and ends are absent.
    flux_density = None if distance is None else (2e-7 * current_a) / distance
    return {
        "name": branch.name,
        "current_a": current_a,
        "load_voltage_v": bus_v - drop,
        "voltage_drop_v": drop,
        "heat_w": current_a * drop,
        "resistance_ohm": resistance,
        "magnetic_probe_distance_m": distance,
        "isolated_dc_flux_density_t": flux_density,
        "wire_temperature_c": temperature_c,
        "wire_thermal_source": branch.wire.thermal.source if branch.wire.thermal else None,
        "source": branch.wire.source,
    }


@gated("classical.solve_dc")
def solve_dc(
    pack: BatteryPack,
    soc: float,
    blower: LoadBranch,
    power_w: float,
    other_loads: tuple[CurrentLoad, ...],
    *,
    wire_temperatures_c: dict[str, float] | None = None,
) -> dict:
    """Solve the high-voltage DC equilibrium for parallel branches."""
    if not math.isfinite(power_w) or power_w < 0:
        raise ValueError("blower power must be finite and nonnegative")
    ocv = pack.open_circuit_voltage(soc)
    auxiliary_a = sum(load.current_a for load in other_loads)
    temperatures = wire_temperatures_c or {}
    blower_temperature = temperatures.get(blower.name)
    resistance = pack.resistance_ohm + blower.wire.resistance_at_temperature(blower_temperature)
    unloaded_v = ocv - auxiliary_a * pack.resistance_ohm
    discriminant = unloaded_v**2 - 4 * resistance * power_w
    report = {
        "schema": "franklin.classical.dc.v1",
        "evidence": "computed",
        "physical_validation": False,
        "open_circuit_v": ocv,
    }
    if unloaded_v <= 0 or discriminant < 0:
        return {**report, "stop_reason": "no_dc_equilibrium"}
    blower_v = (unloaded_v + math.sqrt(discriminant)) / 2
    blower_a = power_w / blower_v
    pack_a = auxiliary_a + blower_a
    bus_v = ocv - pack_a * pack.resistance_ohm
    branches = [
        _branch_result(blower, bus_v, blower_a, blower_temperature),
        *(
            _branch_result(load, bus_v, load.current_a, temperatures.get(load.name))
            for load in other_loads
        ),
    ]
    undervoltage = [
        branch.name
        for branch, result in zip((blower, *other_loads), branches, strict=True)
        if result["load_voltage_v"] < branch.min_voltage_v
    ]
    stop_reason = None
    if bus_v <= pack.cutoff_v:
        stop_reason = "pack_voltage_cutoff"
    elif undervoltage:
        stop_reason = "load_undervoltage"
    return {
        **report,
        "terminal_voltage_v": bus_v,
        "pack_current_a": pack_a,
        "pack_heat_w": pack_a**2 * pack.resistance_ohm,
        "branches": branches,
        "undervoltage_branches": undervoltage,
        "stop_reason": stop_reason,
    }


class DutyPhase(ClassicalInput):
    name: Label
    duration_s: Positive
    air_path: AirPath
    other_loads: tuple[CurrentLoad, ...]


class ClassicalScenario(ClassicalInput):
    fan: FanCurve
    pack: BatteryPack
    blower: LoadBranch
    phases: Annotated[tuple[DutyPhase, ...], Field(min_length=1)]
    initial_soc: Fraction
    initial_pack_temperature_c: TemperatureC
    ambient_temperature_c: TemperatureC
    step_s: Positive

    @model_validator(mode="after")
    def check_schedule(self) -> ClassicalScenario:
        total_steps = 0
        branch_samples = 0
        for phase in self.phases:
            steps = phase.duration_s / self.step_s
            if steps > 10_000:
                raise ValueError("schedule exceeds 10,000 steps")
            phase_steps = max(1, math.ceil(steps))
            total_steps += phase_steps
            if total_steps > 10_000:
                raise ValueError("schedule exceeds 10,000 steps")
            branch_samples += (phase_steps + 1) * (1 + len(phase.other_loads))
            if branch_samples > 30_000:
                raise ValueError("schedule exceeds 30,000 branch samples")
            names = [self.blower.name, *(load.name for load in phase.other_loads)]
            if len(names) != len(set(names)):
                raise ValueError("load names must be unique within a phase")
        thermal_wires = self.thermal_wires()
        for phase in self.phases:
            for load in phase.other_loads:
                if load.name in thermal_wires and (load.wire.thermal != thermal_wires[load.name]):
                    raise ValueError(
                        f"wire thermal parameters change across phases for {load.name}"
                    )
        return self

    def thermal_wires(self) -> dict[str, WireThermal]:
        models = {}
        if self.blower.wire.thermal is not None:
            models[self.blower.name] = self.blower.wire.thermal
        for phase in self.phases:
            for load in phase.other_loads:
                if load.wire.thermal is not None:
                    models[load.name] = load.wire.thermal
        return models


StopReason = Literal[
    "schedule_complete",
    "capacity_exhausted",
    "pack_voltage_cutoff",
    "load_undervoltage",
    "no_dc_equilibrium",
]


@gated("classical.simulate_classical")
def simulate_classical(scenario: ClassicalScenario) -> dict:
    """Run a single declared duty schedule with sampled electrical cutoffs."""
    pack = scenario.pack
    soc = scenario.initial_soc
    temperature = scenario.initial_pack_temperature_c
    elapsed = 0.0
    thermal_wires = scenario.thermal_wires()
    wire_temperatures = {name: model.initial_temperature_c for name, model in thermal_wires.items()}
    stop_reason: StopReason = "schedule_complete"
    trace = []
    airflow = []
    for index, phase in enumerate(scenario.phases):
        air = solve_airflow(scenario.fan, phase.air_path)
        airflow.append({"phase": phase.name, **air})
        steps = max(1, math.ceil(phase.duration_s / scenario.step_s))
        phase_step = phase.duration_s / steps
        for tick in range(steps + 1):
            dc = solve_dc(
                pack,
                soc,
                scenario.blower,
                air["fan_input_power_w"],
                phase.other_loads,
                wire_temperatures_c=wire_temperatures,
            )
            trace.append(
                {
                    "phase_index": index,
                    "time_s": elapsed,
                    "soc": soc,
                    "pack_temperature_c": temperature,
                    "dc": dc,
                }
            )
            if soc <= 0:
                stop_reason = "capacity_exhausted"
                break
            if dc["stop_reason"] is not None:
                stop_reason = dc["stop_reason"]
                break
            if tick == steps:
                break
            discharge_per_s = dc["pack_current_a"] / (3600 * pack.capacity_ah)
            duration = phase_step
            if discharge_per_s * phase_step >= soc:
                duration = soc / discharge_per_s
                soc = 0.0
            else:
                soc -= discharge_per_s * duration
            temperature = pack.temperature_after(
                temperature,
                scenario.ambient_temperature_c,
                dc["pack_heat_w"],
                duration,
            )
            wire_heat = {branch["name"]: branch["heat_w"] for branch in dc["branches"]}
            for name, model in thermal_wires.items():
                wire_temperatures[name] = _advance_temperature_c(
                    wire_temperatures[name],
                    scenario.ambient_temperature_c,
                    wire_heat.get(name, 0.0),
                    duration,
                    model.heat_capacity_j_k,
                    model.heat_loss_w_k,
                )
            elapsed += duration
        if stop_reason != "schedule_complete":
            break
    report = {
        "schema": "franklin.classical.duty_cycle.v1",
        "status": "computed",
        "evidence": "computed",
        "physical_validation": False,
        "input_sha256": content_hash(scenario.model_dump(mode="json")),
        "battery_source": pack.source,
        "elapsed_s": elapsed,
        "stop_reason": stop_reason,
        "airflow": airflow,
        "trace": trace,
    }
    return {**report, "artifact_sha256": content_hash(report)}
