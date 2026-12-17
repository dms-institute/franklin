from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from physical_agent.cli import run_cli
from physical_agent.core.primitives import content_hash
from physical_agent.hardware.classical import ClassicalScenario, simulate_classical, solve_airflow
from physical_agent.hardware.electrical import copper_wire_resistance_ohm

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/classical/vacuum-rover.json"


@pytest.fixture
def vacuum() -> ClassicalScenario:
    return ClassicalScenario.model_validate_json(FIXTURE.read_bytes())


def test_restriction_and_leak_balance(vacuum: ClassicalScenario) -> None:
    clean, restricted = (solve_airflow(vacuum.fan, phase.air_path) for phase in vacuum.phases)
    for phase, report in zip(vacuum.phases, (clean, restricted), strict=True):
        path = phase.air_path
        useful = report["useful_inlet_flow_m3_s"]
        leak = report["leak_flow_m3_s"]
        flow = report["flow_m3_s"]
        assert useful + leak == pytest.approx(flow)
        assert path.leak_loss_pa_s2_per_m6 is not None
        assert path.inlet_loss_pa_s2_per_m6 * useful**2 == pytest.approx(
            path.leak_loss_pa_s2_per_m6 * leak**2
        )
        assert report["fan_pressure_pa"] == pytest.approx(
            report["suction_pa"]
            + (path.duct_loss_pa_s2_per_m6 + path.filter_loss_pa_s2_per_m6) * flow**2
        )
    assert restricted["flow_m3_s"] < clean["flow_m3_s"]
    assert restricted["fan_input_power_w"] < clean["fan_input_power_w"]
    sealed = vacuum.phases[0].air_path.model_copy(update={"leak_loss_pa_s2_per_m6": None})
    assert solve_airflow(vacuum.fan, sealed)["leak_flow_m3_s"] == 0


def test_dc_power_balance_and_thermal_integration(vacuum: ClassicalScenario) -> None:
    report = simulate_classical(vacuum)
    assert report["stop_reason"] == "schedule_complete"
    assert report["physical_validation"] is False
    assert report["elapsed_s"] == pytest.approx(60)
    first, next_sample = report["trace"][:2]
    dc = first["dc"]
    blower, drive = dc["branches"]
    assert dc["pack_current_a"] == pytest.approx(blower["current_a"] + drive["current_a"])
    assert blower["load_voltage_v"] * blower["current_a"] == pytest.approx(
        report["airflow"][0]["fan_input_power_w"]
    )
    assert blower["resistance_ohm"] == copper_wire_resistance_ohm(20, 1.2, 1)
    assert dc["open_circuit_v"] * dc["pack_current_a"] == pytest.approx(
        dc["pack_heat_w"]
        + sum(
            branch["load_voltage_v"] * branch["current_a"] + branch["heat_w"]
            for branch in dc["branches"]
        )
    )
    assert next_sample["soc"] == pytest.approx(
        first["soc"] - dc["pack_current_a"] / (3600 * vacuum.pack.capacity_ah)
    )
    assert next_sample["pack_temperature_c"] > first["pack_temperature_c"]
    assert report["trace"][-1]["pack_temperature_c"] > next_sample["pack_temperature_c"]
    clean_end, restricted_start = report["trace"][30:32]
    assert clean_end["time_s"] == restricted_start["time_s"]
    assert clean_end["dc"]["terminal_voltage_v"] < restricted_start["dc"]["terminal_voltage_v"]


@pytest.mark.parametrize(
    ("change", "value", "reason"),
    [
        ("resistance_ohm", 10, "no_dc_equilibrium"),
        ("cutoff_v", 15.9, "pack_voltage_cutoff"),
    ],
)
def test_battery_failure_stops_at_start(
    vacuum: ClassicalScenario,
    change: str,
    value: float,
    reason: str,
) -> None:
    pack = vacuum.pack.model_copy(update={change: value})
    report = simulate_classical(vacuum.model_copy(update={"pack": pack}))
    assert report["stop_reason"] == reason
    assert report["elapsed_s"] == 0
    assert len(report["trace"]) == 1


def test_load_undervoltage_names_affected_branch(vacuum: ClassicalScenario) -> None:
    blower = vacuum.blower.model_copy(update={"min_voltage_v": 16.8})
    report = simulate_classical(vacuum.model_copy(update={"blower": blower}))
    assert report["stop_reason"] == "load_undervoltage"
    assert report["trace"][0]["dc"]["undervoltage_branches"] == ["blower"]


def test_capacity_exhaustion_within_step(vacuum: ClassicalScenario) -> None:
    pack = vacuum.pack.model_copy(
        update={
            "capacity_ah": 0.001,
            "cutoff_v": 5,
            "heat_loss_w_k": 0,
        }
    )
    blower = vacuum.blower.model_copy(update={"min_voltage_v": 5})
    report = simulate_classical(vacuum.model_copy(update={"pack": pack, "blower": blower}))
    first, last = report["trace"]
    assert report["stop_reason"] == "capacity_exhausted"
    dc = first["dc"]
    duration = report["elapsed_s"]
    assert duration == pytest.approx(vacuum.initial_soc * 3.6 / dc["pack_current_a"])
    assert last["soc"] == 0
    assert last["pack_temperature_c"] == pytest.approx(
        vacuum.initial_pack_temperature_c + dc["pack_heat_w"] * duration / pack.heat_capacity_j_k
    )


def test_wire_temperature_feeds_back_and_probe_uses_dc_current() -> None:
    payload = json.loads(FIXTURE.read_bytes())
    payload["blower"]["wire"].update(
        {
            "magnetic_probe_distance_m": 0.01,
            "thermal": {
                "source": "test heat capacity and cooling",
                "initial_temperature_c": 20,
                "heat_capacity_j_k": 5,
                "heat_loss_w_k": 0,
            },
        }
    )
    report = simulate_classical(ClassicalScenario.model_validate(payload))
    first, second = (sample["dc"]["branches"][0] for sample in report["trace"][:2])
    assert first["wire_temperature_c"] == 20
    assert first["isolated_dc_flux_density_t"] == pytest.approx(first["current_a"] * 2e-7 / 0.01)
    assert second["wire_temperature_c"] == pytest.approx(20 + first["heat_w"] / 5)
    assert second["resistance_ohm"] > first["resistance_ohm"]


def test_inactive_wire_cools_between_load_phases() -> None:
    payload = json.loads(FIXTURE.read_bytes())
    drive = payload["phases"][0]["other_loads"][0]
    drive["wire"]["thermal"] = {
        "source": "test heat capacity and cooling",
        "initial_temperature_c": 30,
        "heat_capacity_j_k": 5,
        "heat_loss_w_k": 0.5,
    }
    payload["phases"].append({**payload["phases"][0], "name": "restarted"})
    payload["phases"][1]["other_loads"] = []
    report = simulate_classical(ClassicalScenario.model_validate(payload))
    before = report["trace"][30]["dc"]["branches"][1]["wire_temperature_c"]
    after = report["trace"][62]["dc"]["branches"][1]["wire_temperature_c"]
    assert after == pytest.approx(22 + (before - 22) * math.exp(-0.5 * 30 / 5))


def test_branch_sample_budget_binds_even_when_step_budget_passes() -> None:
    payload = json.loads(FIXTURE.read_bytes())
    phase = payload["phases"][0]
    sample = phase["other_loads"][0]
    phase["duration_s"] = 700 * payload["step_s"]
    phase["other_loads"] = [{**sample, "name": f"drive-{index}"} for index in range(45)]
    with pytest.raises(ValidationError, match="30,000 branch samples"):
        ClassicalScenario.model_validate(payload)


def test_missing_battery_resistance_is_rejected() -> None:
    payload = json.loads(FIXTURE.read_bytes())
    del payload["pack"]["resistance_ohm"]
    with pytest.raises(ValidationError, match="resistance_ohm"):
        ClassicalScenario.model_validate(payload)


def test_cli_emits_coupled_report(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(["simulate-classical", str(FIXTURE)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["schema"] == "franklin.classical.duty_cycle.v1"
    assert len(result["input_sha256"]) == 64
    assert result["artifact_sha256"] == content_hash(
        {
            key: value
            for key, value in result.items()
            if key not in {"artifact_sha256", "harness_orientation"}
        }
    )
