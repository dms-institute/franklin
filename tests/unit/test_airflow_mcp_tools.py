from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from physical_agent.hardware.rotor_interference import (
    ClearanceInput,
    check_rotor_disk_clearance,
    disk_overlap_warnings,
    run_rotor_hover,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/classical"
QUAD = {
    "source": "test quad",
    "mass_kg": 1.2,
    "rotor_count": 4,
    "diameter_m": 0.254,
    "air_density_kg_m3": 1.225,
    "figure_of_merit": 0.7,
    "shaft_power_available_each_w": 120.0,
}


def _ring(radius: float, diameter: float, n: int = 4) -> list[dict]:
    return [
        {
            "name": f"r{i}",
            "center_m": [radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n), 0.0],
            "axis": [0, 0, 1],
            "diameter_m": diameter,
        }
        for i in range(n)
    ]


@pytest.fixture(scope="module")
def tools(tmp_path_factory: pytest.TempPathFactory) -> dict:
    from physical_agent.hardware.design_session import DesignSessionRegistry
    from physical_agent.mcp_server import build_server

    tmp = tmp_path_factory.mktemp("mcp")
    server = build_server(design_registry=DesignSessionRegistry(workspace=tmp), workspace=str(tmp))
    return server._tool_manager._tools


def test_tools_registered(tools: dict) -> None:
    for name in (
        "simulate_rotor_hover",
        "simulate_vacuum_airflow",
        "check_rotor_clearance",
        "check_rotor_clearance_for_session",
        "simulate_rotor_hover_for_session",
    ):
        assert name in tools


def test_tools_listed_in_harness_phase() -> None:
    from physical_agent.hardware import engineering_harness

    text = Path(engineering_harness.__file__).read_text()
    for name in ("simulate_rotor_hover", "simulate_vacuum_airflow", "check_rotor_clearance"):
        assert f'"{name}"' in text


def test_hover_tool_labels_and_values(tools: dict) -> None:
    out = json.loads(tools["simulate_rotor_hover"].fn(scenario=QUAD))
    assert out["ok"] and out["method"] == "momentum_theory"
    assert out["evidence"] == "estimated"
    labels = out["evidence_labels"]
    assert labels["induced_velocity_m_s"] == "estimated"
    assert labels["figure_of_merit"] == "declared"
    assert out["thrust_required_n"] == pytest.approx(1.2 * 9.80665)
    t = out["thrust_required_each_n"]
    area = math.pi * 0.127**2
    assert out["induced_velocity_m_s"] == pytest.approx(math.sqrt(t / (2 * 1.225 * area)))
    assert out["thrust_available_n"] > out["thrust_required_n"]
    assert out["missing"] == []


def test_hover_without_fom_reports_missing_power(tools: dict) -> None:
    scenario = {**QUAD, "figure_of_merit": None}
    out = json.loads(tools["simulate_rotor_hover"].fn(scenario=scenario))
    assert out["ok"]
    assert out["shaft_power_required_w"] is None
    assert out["evidence_labels"]["figure_of_merit"] == "missing"
    assert "shaft_power_required_w" in out["missing"]
    assert out["ideal_power_w"] > 0


@pytest.mark.parametrize(
    ("patch", "kind"),
    [
        ({"mass_kg": None}, "missing"),
        ({"diameter_m": -1.0}, "validation"),
        ({"figure_of_merit": 1.5}, "validation"),
        ({"bogus": 1}, "validation"),
    ],
)
def test_hover_faults_are_typed(tools: dict, patch: dict, kind: str) -> None:
    out = json.loads(tools["simulate_rotor_hover"].fn(scenario={**QUAD, **patch}))
    assert out["ok"] is False
    assert out["error_kind"] == kind
    assert "Traceback" not in json.dumps(out)


def test_hover_warns_on_overlapping_disks(tools: dict) -> None:
    rotors = _ring(0.12, 0.254)  # adjacent spacing 0.17 m < 0.254 m
    out = json.loads(tools["simulate_rotor_hover"].fn(scenario=QUAD, rotors=rotors))
    assert out["warnings"] and out["disk_area_assumption_valid"] is False
    clear = json.loads(tools["simulate_rotor_hover"].fn(scenario=QUAD, rotors=_ring(0.25, 0.254)))
    assert clear["warnings"] == [] and clear["disk_area_assumption_valid"]


def test_vacuum_tool_runs_fixture_and_faults(tools: dict) -> None:
    scenario = json.loads((FIXTURES / "vacuum-rover.json").read_text())
    out = json.loads(tools["simulate_vacuum_airflow"].fn(scenario=scenario))
    assert out["ok"] and out["schema"] == "franklin.classical.duty_cycle.v1"
    assert out["evidence_labels"]["fan_curve"] == "declared"
    bad = json.loads(tools["simulate_vacuum_airflow"].fn(scenario={"fan": {}}))
    assert bad["ok"] is False and bad["error_kind"] == "validation" and bad["missing"]


def test_parallel_disk_clearance_exact() -> None:
    data = ClearanceInput(rotors=_ring(0.1, 0.1), min_tip_clearance_m=0.01)
    report = check_rotor_disk_clearance(data)
    adjacent = [p for p in report["pairs"] if p["method"] == "exact_parallel"]
    gaps = sorted(p["clearance_m"] for p in adjacent)
    assert gaps[0] == pytest.approx(0.1 * math.sqrt(2) - 0.1)
    assert gaps[-1] == pytest.approx(0.2 - 0.1)
    assert report["passed"]
    assert report == check_rotor_disk_clearance(data)  # deterministic


def test_overlapping_and_stacked_disks() -> None:
    rotors = [
        {"name": "a", "center_m": [0, 0, 0], "axis": [0, 0, 1], "diameter_m": 0.2},
        {"name": "b", "center_m": [0.15, 0, 0], "axis": [0, 0, 1], "diameter_m": 0.2},
        {"name": "c", "center_m": [0, 0, 0.05], "axis": [0, 0, -1], "diameter_m": 0.2, "thickness_m": 0.01},
    ]
    report = check_rotor_disk_clearance(ClearanceInput(rotors=rotors, min_tip_clearance_m=0.0))
    by = {(p["a"], p["b"]): p for p in report["pairs"]}
    assert by[("a", "b")]["clearance_m"] == pytest.approx(-0.05)
    assert by[("a", "b")]["interference"] and not by[("a", "b")]["passed"]
    assert by[("a", "c")]["clearance_m"] == pytest.approx(0.045)
    assert not report["passed"]
    assert len(disk_overlap_warnings(rotors)) == 3


def test_disk_vs_box_axis_aligned_and_sampled() -> None:
    box = {"name": "hub", "min_m": [-0.02, -0.02, -0.01], "max_m": [0.02, 0.02, 0.01]}
    rotor = {"name": "r", "center_m": [0.1, 0, 0], "axis": [0, 0, 1], "diameter_m": 0.1}
    exact = check_rotor_disk_clearance(
        ClearanceInput(rotors=[rotor], obstacles=[box], min_tip_clearance_m=0.04)
    )["pairs"][0]
    assert exact["method"] == "exact_axis_aligned"
    assert exact["clearance_m"] == pytest.approx(0.03)
    assert exact["passed"] is False
    tilted = {**rotor, "axis": [0, 1, 1]}
    sampled = check_rotor_disk_clearance(
        ClearanceInput(rotors=[tilted], obstacles=[box], min_tip_clearance_m=0.0)
    )["pairs"][0]
    assert sampled["method"] == "sampled"
    assert 0 < sampled["clearance_m"] < 0.08


def test_clearance_tool_requires_min_clearance_and_validates(tools: dict) -> None:
    fn = tools["check_rotor_clearance"].fn
    missing = json.loads(fn(rotors=_ring(0.1, 0.1)))
    assert missing["error_kind"] == "missing"
    bad = json.loads(fn(rotors=[{"center_m": [0, 0], "axis": [0, 0, 1], "diameter_m": 0.1}], min_tip_clearance_m=0.0))
    assert bad["error_kind"] == "validation"
    zero_axis = json.loads(fn(rotors=[{"center_m": [0, 0, 0], "axis": [0, 0, 0], "diameter_m": 0.1}], min_tip_clearance_m=0.0))
    assert zero_axis["error_kind"] == "validation"
    ok = json.loads(fn(rotors=_ring(0.1, 0.1), obstacles=[], min_tip_clearance_m=0.005))
    assert ok["ok"] and ok["passed"]


def test_session_variants(tools: dict) -> None:
    opened = json.loads(tools["open_design_session"].fn(sample="chair"))
    sid = opened["session_id"]
    hover = json.loads(tools["simulate_rotor_hover_for_session"].fn(session_id=sid))
    assert hover["ok"] is False and hover["error_kind"] == "missing"
    assert "rotor_count" in hover["missing"] and "air_density_kg_m3" in hover["missing"]
    clear = json.loads(tools["check_rotor_clearance_for_session"].fn(session_id=sid, min_tip_clearance_m=0.003))
    assert clear["ok"] is False and clear["error_kind"] == "missing"


def test_wren4_fixtures_cite_sources_and_run() -> None:
    rotor = json.loads((FIXTURES / "wren4_v05_rotor.json").read_text())
    clearance = json.loads((FIXTURES / "wren4_v05_clearance.json").read_text())
    for data in (rotor, clearance):
        assert data["source"]["design_files"]
        assert data["missing"]
    out = run_rotor_hover(rotor["scenario"], rotor["rotors"])
    assert out["ok"] is False and "mass_kg" in out["missing"]
    report = check_rotor_disk_clearance(
        ClearanceInput.model_validate(
            {k: clearance[k] for k in ("rotors", "obstacles", "min_tip_clearance_m", "disk_thickness_m")}
        )
    )
    assert report["passed"]
    assert report["worst_pair"]["b"] == "hub_76x66"
