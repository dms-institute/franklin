# SPDX-License-Identifier: Apache-2.0
"""Cold starts can use recent sightings to complete a stable landmark triangle."""

import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("scipy")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "environments"))
sys.path.insert(0, str(ROOT / "tests" / "unit"))

from franklin_environments.locate import (  # noqa: E402
    Finder,
    Lens,
    Pose,
    _nowhere,
    from_things,
)
from franklin_environments.memory import Memory  # noqa: E402
from franklin_environments.sight import opening_ids, walls  # noqa: E402
from test_environments_memory import T, flat  # noqa: E402


@pytest.mark.parametrize("second,age,found", [
    ("plant", 600, True),
    ("plant", 1200, False),
    ("bottle", 600, False),
])
def test_recent_cup_needs_two_stable_anchors(second, age, found):
    memory = Memory(flat(), now=T)
    seen = []
    for kind, (x, y, z) in [
        ("chair", (1, 0.4, 1)), (second, (3, 0.5, 1)), ("cup", (2, 0.8, 1.4))
    ]:
        made = memory.tell(kind, position=(x, y, z), now=T)
        memory.things[made["id"]]["sd_m"] = 0.03  # As well known as a thing that was seen.
        seen.append({"kind": kind, "from_camera": [x - 2, 1.5 - y, 2.8 - z],
                     "sd_m": 0.02})
    pose, used, why = from_things(memory, seen, T + age)
    assert (pose is not None) == found
    if found:
        assert len(used) == 3
        assert pose.at == pytest.approx([2, 1.5, 2.8])
    else:
        assert "Too few" in why


def test_a_vaguely_known_position_is_no_start():
    spots = {"chair": ROOM["chair"], "plant": ROOM["plant"], "cup": (2, 0.8, 1.4)}
    # Places that a person told may be 20 cm off, so the camera could be a metre off.
    assert from_things(known(**spots), sighted(**spots), T + 60)[0] is None


ROOM = {"chair": (1, 0.4, 1), "plant": (3, 0.5, 1), "lamp": (3.4, 1.2, 2.2),
        "bottle": (2, 0.8, 0.6)}
EYE = np.array([2, 1.5, 2.8])


def known(**spots):
    memory = Memory(flat(), now=T)
    for kind, spot in spots.items():
        memory.tell(kind, position=spot, now=T)
    return memory


def sighted(eye=EYE, **spots):
    """A camera that looks along -z: right is +x, down is -y, ahead is -z."""
    return [{"kind": kind, "from_camera": [x - eye[0], eye[1] - y, eye[2] - z]}
            for kind, (x, y, z) in spots.items()]


def test_two_things_never_place_a_lost_camera():
    spots = {kind: ROOM[kind] for kind in ("chair", "plant")}
    pose, _, why = from_things(known(**spots), sighted(**spots), T + 60, up=(0, -1, 0))
    assert pose is None and "Too few" in why


def test_three_things_and_the_way_up_place_a_lost_camera():
    spots = {kind: ROOM[kind] for kind in ("chair", "plant", "lamp")}
    pose, used, _ = from_things(known(**spots), sighted(**spots), T + 60, up=(0, -1, 0))
    assert len(used) == 3 and pose.at == pytest.approx(EYE, abs=0.02)
    # The same picture with a camera that feels itself lying on its side does not fit.
    assert from_things(known(**spots), sighted(**spots), T + 60, up=(1, 0, 0))[0] is None


def test_sightings_add_up_only_when_the_steps_are_told():
    spots = {kind: ROOM[kind] for kind in ("chair", "plant", "lamp")}
    memory = known(**spots)
    first = sighted(chair=ROOM["chair"], plant=ROOM["plant"])
    there = EYE + [0.5, 0, 0]
    second = sighted(there, lamp=ROOM["lamp"])
    for told in (True, False):
        finder = Finder(memory.place, Lens((640, 480), 500.0), memory)
        assert finder.see(things=first, now=T + 60, up=(0, -1, 0))["status"] == "lost"
        if told:
            finder.step(move=(0.5, 0, 0))
        answer = finder.see(things=second, now=T + 61, up=(0, -1, 0))
        assert (answer["status"] == "found") == told
        if told:
            assert answer["camera"]["position"] == pytest.approx(there.tolist(), abs=0.05)


def test_a_position_that_sees_through_walls_is_counted_against():
    place = flat()
    solid = walls(place, dict.fromkeys(opening_ids(place), "open"))
    pose = Pose(EYE, np.diag([1.0, -1, -1]), np.eye(6) * 1e-6)
    offs = [np.array(one["from_camera"], float) for one in sighted(
        chair=ROOM["chair"], far=(2, 1, -6), beyond=(6.5, 1.0, 2.8))]
    assert _nowhere(place, solid, pose, offs[:1], [True]) == 0
    assert _nowhere(place, solid, pose, offs[:2], [True] * 2) == 1
    hidden = _nowhere(place, solid, pose, offs, [True] * 3)
    assert hidden == 2  # The third is in the hall, behind the wall.
    assert _nowhere(place, solid, pose, offs, [True, True, False]) == 1  # Seen before a step.


def test_the_service_takes_the_way_up_and_refuses_nonsense(tmp_path):
    from franklin_environments.service import Service

    spots = {kind: ROOM[kind] for kind in ("chair", "plant", "lamp")}
    service = Service(tmp_path, flat())
    for kind, spot in spots.items():
        service.memory.tell(kind, position=spot, now=T)
    for bad in ((0, 0, 0), (0, 1), (0, float("nan"), 1)):
        with pytest.raises(ValueError, match="up has three"):
            service.locate(things=sighted(**spots), now=T + 60, up=bad)
    answer = service.locate(things=sighted(**spots), now=T + 60, up=(0, -1, 0))
    assert answer["status"] == "found"
