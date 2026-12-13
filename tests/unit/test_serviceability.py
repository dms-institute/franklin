import json
from copy import deepcopy
from pathlib import Path

import pytest

service = pytest.importorskip("physical_agent.tutorials.service")


def example(name):
    return json.loads(
        (Path(__file__).parents[2] / "examples/tutorials" / f"{name}.json").read_text()
    )


def test_roller_removal_and_irreversible_joint():
    scene = example("roller")
    result = service.assess(scene, ["wheel"])
    repair = result["repairs"][0]
    assert repair["removal_order"] == ["retainer", "washer", "wheel"]
    assert repair["extra_parts"] == 2
    assert repair["reassembly_order"] == repair["removal_order"][::-1]
    assert result["physical_validation"] is False
    scene["objects"][-1]["motion"]["reversible"] = False
    result = service.optimize({"locked": scene}, ["wheel"])
    assert result["preferred"] is None
    assert result["candidates"]["locked"]["repairs"][0]["extra_parts"] is None


def test_mount_search_keeps_design_and_respects_external_constraints():
    scene = example("service-bay")
    original = deepcopy(scene)
    args = (scene, ["bridge"], [[0.032, 0, 0], [0.05, 0, 0]], ["module"])
    result = service.search_mounts(*args)
    assert result["preferred"] == "mount_1"
    assert scene == original
    assert (
        result["candidates"]["mount_0"]["repairs"][0]["blockers"]["bridge"]["reason"]
        == "tool or hand access"
    )
    assert result["candidates"]["mount_1"]["repairs"][0]["extra_parts"] == 0
    assert service.search_mounts(*args, check=lambda s: s == original)["preferred"] == "baseline"
    assert service.search_mounts(*args, check=lambda s: False)["preferred"] is None


def test_geometry_alone_detects_obstruction_beyond_short_approach():
    scene = example("service-bay")
    m = scene["objects"][1]["motion"]
    del m["access"]
    m["travel_m"] = 0.002
    repair = service.assess(scene, ["module"])["repairs"][0]
    assert repair["blockers"]["bridge"]["reason"] == "extraction path"
    assert repair["removal_order"] == ["bridge", "module"]


def test_missing_tool_and_unknown_target():
    scene = example("roller")
    del scene["objects"][-1]["motion"]["tool"]
    assert service.optimize({"unknown": scene}, ["wheel"])["ranking"] == []
    with pytest.raises(ValueError):
        service.assess(scene, ["missing"])


def test_blocked_build_excluded_and_tool_changes_ranked():
    scene = example("service-bay")
    scene["objects"][1]["motion"]["tool"] = "driver"
    scene["objects"][2]["motion"]["tool"] = "driver"
    mixed = deepcopy(scene)
    mixed["objects"][2]["motion"]["tool"] = "wrench"
    blocked = deepcopy(scene)
    blocked["objects"][1:] = blocked["objects"][1:][::-1]
    result = service.optimize({"mixed": mixed, "same": scene, "blocked": blocked}, ["module"])
    assert result["ranking"] == ["same", "mixed"]
    assert "bridge" in result["candidates"]["blocked"]["build"]["review"]["module"]
