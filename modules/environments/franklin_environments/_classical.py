# SPDX-License-Identifier: Apache-2.0
"""The one door to Franklin Classical, wherever this copy of Franklin keeps it."""

try:  # Classical as its own module.
    from franklin_classical.classical import AirPath, FanCurve, FanPoint, WireLoop, solve_airflow
except ModuleNotFoundError as error:
    if error.name != "franklin_classical":
        raise
    from physical_agent.hardware.classical import (
        AirPath,
        FanCurve,
        FanPoint,
        WireLoop,
        solve_airflow,
    )

__all__ = ["AirPath", "FanCurve", "FanPoint", "WireLoop", "solve_airflow"]
