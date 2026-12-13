import json
from pathlib import Path

import pytest

from physical_agent.tutorials.preview import preview_guide, scene_steps

np = pytest.importorskip("numpy")
motion = pytest.importorskip("physical_agent.tutorials.motion")


@pytest.fixture
def roller():
    return json.loads((Path(__file__).parents[2] / "examples/tutorials/roller.json").read_text())


def test_dependency_order_and_thread_motion(roller):
    objects = roller["objects"][::-1]
    roller["objects"] = objects
    records = scene_steps(roller)
    plan = motion.compile_plan(records, motion.parts_from_scene(objects))
    assert plan[-1]["installed"] == ["base", "wheel", "washer", "retainer"]
    track = plan[-2]["tracks"][0]
    assert track["kind"] == "screw"
    assert "6 turns" in preview_guide("Demo", records, plan)
    rot, offset = motion.transform(track, 1)
    np.testing.assert_allclose(rot, np.eye(3))
    np.testing.assert_allclose(offset, 0)
    rot, _ = motion.transform(track, 1 - track["pitch_m"] / 2 / track["travel_m"])
    assert np.trace(rot) == pytest.approx(-1)


@pytest.mark.parametrize("missing", [True, False])
def test_unresolved_motion_is_review_only(roller, missing):
    objects = roller["objects"]
    if missing:
        del objects[-1]["motion"]["pitch_m"]
    else:
        objects[-1]["motion"]["axis"] = [1, 0, 0]
    records = scene_steps(roller)
    plan = motion.compile_plan(records, motion.parts_from_scene(objects))
    assert plan[-2]["tracks"][0]["kind"] == "review"
    assert "Final position only" in preview_guide("Demo", records, plan)


@pytest.mark.parametrize("dependency", ["missing", "retainer"])
def test_bad_dependencies(roller, dependency):
    roller["objects"][0]["requires"] = [dependency]
    with pytest.raises(ValueError):
        scene_steps(roller)
