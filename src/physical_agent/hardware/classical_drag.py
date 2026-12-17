"""Steady aerodynamic loads for configurations with a declared drag coefficient."""

from pydantic import BaseModel, ConfigDict, Field

from .aero_loads import quadratic_drag_n


class DragConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    drag_coefficient: float = Field(ge=0, le=10)
    frontal_area_m2: float = Field(gt=0, le=1000)


class DragSweep(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    air_density_kg_m3: float = Field(gt=0, le=3)
    max_airspeed_m_s: float = Field(gt=0, le=150)
    configurations: list[DragConfiguration] = Field(min_length=1, max_length=8)


def solve_drag_sweep(sweep: DragSweep) -> dict:
    rows = []
    for index in range(7):
        speed = sweep.max_airspeed_m_s * index / 6
        loads = []
        for configuration in sweep.configurations:
            drag = quadratic_drag_n(
                speed,
                sweep.air_density_kg_m3,
                configuration.frontal_area_m2 * configuration.drag_coefficient,
            )
            loads.append({"drag_n": drag, "aero_power_w": drag * speed})
        rows.append({"airspeed_m_s": speed, "loads": loads})
    return {"rows": rows, "physical_validation": False}
