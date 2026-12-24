import copy

import pytest

from physical_agent.hardware.system_trade import compare_systems


def candidate(name, unit, shared, performance):
    return {"id": name, "cost_lines": [
        {"id": "body", "role": "device", "scope": "per_unit", "kind": "estimated", "total_minor": unit, "source": "fixture"},
        {"id": "tool", "role": "equipment", "scope": "shared", "kind": "estimated", "total_minor": shared, "source": "fixture"}],
        "checks": {"safe": {"status": "pass", "source": "fixture"}},
        "performance": {"metric": "service_s", "value": performance, "kind": "simulated", "source": "fixture"}}


def contract():
    return {"currency": "USD", "units": 2, "metric": "service_s", "minimum_metric": 60,
            "required_roles": ["device", "equipment"], "required_checks": ["safe"],
            "candidates": [candidate("cheap-body", 1000, 6000, 80), candidate("low-system", 2000, 1000, 90),
                           candidate("high-performance", 3000, 1000, 120), candidate("dominated", 4000, 1000, 90)]}


def test_complete_cost_and_frontier():
    c = contract()
    report = compare_systems(c)
    assert report["cheapest_eligible_id"] == "low-system"
    assert report["pareto_ids"] == ["low-system", "high-performance"]
    assert report["results"][1]["first_build_minor"] == 5000
    assert report["results"][1]["shared_minor"] == 1000
    assert report == compare_systems(copy.deepcopy(c))
    assert not report["physical_validation"] and not report["purchase_authorized"]


def test_missing_cost_failed_gate_and_short_performance_cannot_win():
    c = contract()
    c["candidates"][0]["cost_lines"].pop()
    c["candidates"][1]["checks"]["safe"]["status"] = "missing"
    c["candidates"][2]["performance"]["value"] = 59
    c["candidates"][3]["cost_lines"][0]["total_minor"] = None
    result = compare_systems(c)
    assert result["cheapest_eligible_id"] is None
    assert result["results"][0]["first_build_minor"] is None
    assert "missing_role:equipment" in result["results"][0]["issues"]
    assert "check:safe" in result["results"][1]["issues"]
    assert "performance:below_minimum" in result["results"][2]["issues"]
    assert "cost:body" in result["results"][3]["issues"]


def test_owned_requires_source_and_budget_is_frozen():
    c = contract()
    c["maximum_first_build_minor"] = 4000
    tool = c["candidates"][1]["cost_lines"][1]
    tool.update(kind="owned", total_minor=0, source="")
    assert compare_systems(c)["cheapest_eligible_id"] is None
    tool["source"] = "operator-confirmed inventory"
    assert compare_systems(c)["cheapest_eligible_id"] == "low-system"
    c["candidates"][1]["cost_lines"].append(copy.deepcopy(tool))
    with pytest.raises(ValueError, match="unique"):
        compare_systems(c)
