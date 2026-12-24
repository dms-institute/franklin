from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from physical_agent.hardware.classical_rotor import RotorScenario, solve_rotor_airflow


@pytest.fixture
def quad() -> RotorScenario:
    return RotorScenario(
        source="Synthetic quadrotor hover case",
        mass_kg=1.0,
        rotor_count=4,
        diameter_m=0.25,
        air_density_kg_m3=1.2,
        figure_of_merit=0.6,
    )


def test_hover_conserves_mass_flows_and_power(quad: RotorScenario) -> None:
    report = solve_rotor_airflow(quad)
    area = math.pi * 0.125**2
    induced = report["induced_velocity_m_s"]
    assert report["volume_flow_m3_s"] == pytest.approx(4 * area * induced)
    assert report["far_wake_velocity_m_s"] == pytest.approx(2 * induced)
    assert 2 * quad.air_density_kg_m3 * area * induced**2 == pytest.approx(
        report["thrust_required_each_n"]
    )
    assert report["shaft_power_required_w"] == pytest.approx(
        induced * report["thrust_required_n"] / quad.figure_of_merit
    )
    assert report["thrust_available_n"] is None
    assert report["physical_validation"] is False


def test_static_thrust_from_shaft_power(quad: RotorScenario) -> None:
    hover = solve_rotor_airflow(quad)
    available_each_w = hover["shaft_power_required_w"] / quad.rotor_count
    powered = quad.model_copy(update={"shaft_power_available_each_w": available_each_w})
    report = solve_rotor_airflow(powered)
    assert report["thrust_to_weight"] == pytest.approx(1)
    assert report["thrust_available_n"] == pytest.approx(hover["thrust_required_n"])
    assert report["input_sha256"] != hover["input_sha256"]


@pytest.mark.parametrize("data", [{"air_density_kg_m3": 0.0}, {"figure_of_merit": 1.1}])
def test_rejects_invalid_rotor_inputs(quad: RotorScenario, data: dict) -> None:
    with pytest.raises(ValidationError):
        RotorScenario.model_validate({**quad.model_dump(), **data})
