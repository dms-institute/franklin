"""Static hover airflow for identical, noninteracting rotor disks."""

from __future__ import annotations

import math
from typing import Annotated

from pydantic import Field

from ..core.primitives import content_hash
from ..harness_gate import gated
from .aerial import GRAVITY_M_S2
from .aero_loads import rotor_performance
from .classical import ClassicalInput, Label, Nonnegative, Positive


class RotorScenario(ClassicalInput):
    source: Label
    mass_kg: Positive
    rotor_count: Annotated[int, Field(ge=1)]
    diameter_m: Positive
    air_density_kg_m3: Positive
    figure_of_merit: Annotated[float, Field(gt=0, le=1)]
    shaft_power_available_each_w: Nonnegative | None = None


@gated("classical.solve_rotor_airflow")
def solve_rotor_airflow(scenario: RotorScenario) -> dict:
    """Compute the hover point and estimate static thrust at declared shaft power."""
    weight_n = scenario.mass_kg * GRAVITY_M_S2
    area_each_m2 = math.pi * (scenario.diameter_m / 2) ** 2
    rotor = rotor_performance(
        thrust_n=weight_n / scenario.rotor_count,
        diameter_m=scenario.diameter_m,
        air_density=scenario.air_density_kg_m3,
        figure_of_merit=scenario.figure_of_merit,
    )
    available_n = None
    thrust_to_weight = None
    if scenario.shaft_power_available_each_w is not None:
        # Momentum theory with fixed figure of merit gives P proportional to T^(3/2).
        power_ratio = scenario.shaft_power_available_each_w / rotor.actual_power_w
        thrust_to_weight = power_ratio ** (2 / 3)
        available_n = weight_n * thrust_to_weight
    report = {
        "schema": "franklin.classical.rotor_airflow.v1",
        "status": "computed",
        "evidence": "computed",
        "physical_validation": False,
        "source": scenario.source,
        "input_sha256": content_hash(scenario.model_dump(mode="json")),
        "thrust_required_n": weight_n,
        "thrust_required_each_n": rotor.thrust_n,
        "disk_area_each_m2": area_each_m2,
        "disk_loading_pa": rotor.disc_loading_pa,
        "induced_velocity_m_s": rotor.induced_velocity_m_s,
        "far_wake_velocity_m_s": 2 * rotor.induced_velocity_m_s,
        "volume_flow_m3_s": rotor.induced_velocity_m_s * area_each_m2 * scenario.rotor_count,
        "ideal_power_w": rotor.ideal_power_w * scenario.rotor_count,
        "shaft_power_required_w": rotor.actual_power_w * scenario.rotor_count,
        "thrust_available_n": available_n,
        "thrust_to_weight": thrust_to_weight,
        "assumptions": [
            "Steady static air and equal loading across isolated rotor disks.",
            "Constant figure of merit, with motor and controller losses outside the model.",
            "No ground effect, wake interaction, airframe download, or forward flight.",
        ],
    }
    return {**report, "artifact_sha256": content_hash(report)}
