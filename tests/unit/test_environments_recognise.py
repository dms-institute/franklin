# SPDX-License-Identifier: Apache-2.0
"""Things recognised in pictures: where they stand, and what is asked before it is believed.

The detector here is a stand-in that knows what is there, so these tests say nothing about how
well a real one recognises things."""

from __future__ import annotations

import base64
import sys
import time
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
pytest.importorskip("scipy")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "environments"))
sys.path.insert(0, str(ROOT / "tests" / "unit"))

from franklin_environments.locate import Lens  # noqa: E402
from franklin_environments.memory import Camera, Memory  # noqa: E402
from franklin_environments.recognise import (  # noqa: E402
    MODEL,
    Detection,
    Dfine,
    Picture,
    Recogniser,
    fetch,
)
from franklin_environments.service import Service  # noqa: E402
from test_environments_memory import T, flat  # noqa: E402

SIZE = (960, 720)
LENS = Lens.of(SIZE, 70)
BLANK = np.full((720, 960, 3), 200, np.uint8)


class StandIn:
    """Gives the outlines of boxes as a camera sees them."""

    finds, hit_rate, sure_from, ask_from = ("cup", "chair", "fridge", "sofa"), 0.6, 0.85, 0.35

    def __init__(self, *things):
        self.things, self.camera = things, None

    def __call__(self, picture):
        cam, out = Camera(**self.camera), []
        for kind, sure, middle, size in self.things:
            corners = [np.array(middle) + np.array(size) * np.array(s) / 2
                       for s in np.ndindex(2, 2, 2) for s in [np.array(s) * 2 - 1]]
            seen = (np.array(corners) - cam.position) @ cam.turn().T
            behind_wall = (middle[0] > 4) != (cam.position[0] > 4)
            if behind_wall or (seen[:, 2] < 0.1).any():
                continue
            dots = seen[:, :2] / seen[:, 2:] * LENS.focal_px + np.array(SIZE) / 2
            low, high = dots.min(0).clip(0, SIZE), dots.max(0).clip(0, SIZE)
            if (high - low > 2).all():
                out.append(Detection(kind, sure, (*low, *high)))
        return out


def at(position, to, sd_m=0.02):
    return {"position": list(position), "forward": (np.array(to, float) - position).tolist(),
            "sd_m": sd_m, "sd_deg": 0.5}


def look(able, camera, when=T, **more):
    able.detector.camera = camera
    return able.look(BLANK, LENS, camera, when, **more)


CHAIR = ((1.0, 0.44, 2.2), (0.45, 0.88, 0.45))
CUP = ((2.1, 0.80, 1.0), (0.09, 0.1, 0.09))
FRIDGE = ((3.5, 0.9, 0.5), (0.6, 1.8, 0.6))


def off(answer, middle):
    return float(np.linalg.norm(np.array(answer["position"]) - middle))


def test_a_thing_stands_on_the_surface_below_it():
    memory = Memory(flat(), now=T)
    memory.observe(time=T - 5, seen=[{"kind": "desk", "position": [2, .375, 1],
                                     "size": [1.2, .75, .8]}])
    able = Recogniser(memory, StandIn(("chair", 0.95, *CHAIR), ("cup", 0.95, *CUP)))
    made = look(able, at((3.2, 1.5, 2.6), (1.6, 0.6, 1.5)))
    assert sorted(made["kinds"]) == ["chair", "cup"]
    for kind, middle, most in (("chair", CHAIR[0], 0.3), ("cup", CUP[0], 0.15)):
        answer = memory.where(kind, T)["answers"][0]
        assert off(answer, middle) < most, (kind, answer["position"])
        assert off(answer, middle) < 3 * answer["sd_m"]
        assert answer["size"] is None  # A usual size is never written down as measured.
        assert answer["source"] == "recognised in a picture"


def test_measured_distance_is_used_when_there_is_some():
    able = Recogniser(Memory(flat(), now=T), StandIn(("cup", 0.95, *CUP)))
    camera = at((3.2, 1.5, 2.6), CUP[0])
    far = float(np.linalg.norm(np.array(CUP[0]) - camera["position"])) - 0.045
    look(able, camera, depth_m=np.full((60, 80), far))
    assert off(able.memory.where("cup", T)["answers"][0], CUP[0]) < 0.06


def test_nothing_is_put_behind_a_wall():
    """The chair is taken for one that stands further away than the wall behind it."""
    able = Recogniser(Memory(flat(), now=T), StandIn(("chair", 0.95, (0.4, 1.2, 1.5),
                                                       (0.2, 0.35, 0.2))))
    look(able, at((3.0, 1.2, 1.5), (0.4, 1.2, 1.5)))
    for one in able.memory.all(T):
        assert 0 <= one["position"][0] <= 4 and 0 <= one["position"][2] <= 3


def test_what_is_unsure_waits_for_a_person():
    memory = Memory(flat(), now=T)
    able = Recogniser(memory, StandIn(("chair", 0.5, *CHAIR), ("fridge", 0.6, *FRIDGE)))
    camera = at((3.4, 1.5, 2.8), (2.3, 0.6, 1.2))
    made = look(able, camera)
    assert not made["seen"] and len(made["asked"]) == 2
    assert memory.where("chair", T)["status"] == "never seen"
    look(able, camera, T + 1)
    asked = {one["kind"]: one for one in able.questions()}
    assert len(asked) == 2 and asked["chair"]["room"] == "kitchen"
    assert asked["fridge"]["picture"][:2] == b"\xff\xd8"
    # Another word than the detector's, and a refusal.
    name = able.answer(asked["chair"]["id"], "stool")["id"]
    assert memory.where("stool", T + 2)["answers"][0]["id"] == name
    assert able.answer(asked["fridge"]["id"], None) == {"id": None}
    look(able, camera, T + 3)
    assert "fridge" not in {one["kind"] for one in able.questions()}
    assert memory.where("fridge", T + 3)["status"] == "never seen"
    with pytest.raises(ValueError, match="no question"):
        able.answer(asked["fridge"]["id"], "fridge")


def test_a_known_thing_is_recognised_again_without_asking():
    able = Recogniser(Memory(flat(), now=T), StandIn(("chair", 0.95, *CHAIR)))
    camera = at((3.0, 1.5, 2.8), (1.6, 0.6, 1.6))
    look(able, camera)
    able.detector.things = (("chair", 0.45, *CHAIR),)
    made = look(able, at((3.4, 1.5, 1.2), (1.2, 0.6, 2.0)), T + 60)
    assert made["asked"] == [] and [one["how"] for one in made["seen"]] == ["same"]
    assert len(able.memory.where("chair", T + 60)["answers"]) == 1


def test_many_pictures_place_each_thing_once():
    detector = StandIn(("chair", 0.9, *CHAIR), ("fridge", 0.95, *FRIDGE), ("sofa", 0.4,
                       (5.5, 0.4, 0.6), (1.9, 0.8, 0.8)))
    able = Recogniser(Memory(flat(), now=T), detector)
    spots = [((2.0, 1.5, 0.4), CHAIR[0]), ((3.2, 1.5, 2.6), CHAIR[0]), ((1.0, 1.5, 0.6), CHAIR[0]),
             ((0.6, 1.5, 2.6), FRIDGE[0]), ((2.4, 1.5, 2.6), FRIDGE[0]),
             ((5.5, 1.5, 2.7), (5.5, 0.4, 0.6))]
    # A picture that is shown is also what the stand-in goes by.
    cameras = [at(*spot) for spot in spots]
    told = []

    class Reader:
        def __len__(self):
            return len(cameras)

        def __iter__(self):
            for camera in cameras:
                detector.camera, cam = camera, Camera(**camera)
                yield Picture(BLANK, LENS, np.array(cam.position, float), cam.turn())

    made = able.survey(Reader(), T, tell=lambda done, of: told.append((done, of)))
    assert sorted(made["kinds"]) == ["chair", "fridge"] and told[-1] == (6, 6)
    assert off(able.memory.where("chair", T)["answers"][0], CHAIR[0]) < 0.15
    assert off(able.memory.where("fridge", T)["answers"][0], FRIDGE[0]) < 0.25
    assert [one["kind"] for one in able.questions()] == ["sofa"]


def test_the_routes(tmp_path):
    camera = at((3.0, 1.5, 2.8), (1.6, 0.6, 1.6))
    detector = StandIn(("chair", 0.5, *CHAIR))
    detector.camera = camera
    able = Service(tmp_path, flat(), detector)
    data = base64.b64encode(cv2.imencode(".jpg", BLANK)[1].tobytes()).decode()
    assert able.ask("questions", {})["questions"] == []
    lost = able.ask("recognise", {"picture": data, "fov_deg": 70})
    assert lost["status"] == "lost"
    made = able.ask("recognise", {"picture": data, "fov_deg": 70, "camera": camera})
    assert made["status"] == "found" and len(made["asked"]) == 1
    asked = able.ask("questions", {})
    assert asked["count"] == 1 and base64.b64decode(asked["questions"][0]["picture"])[:2] == \
        b"\xff\xd8"
    able.ask("answer", {"id": asked["questions"][0]["id"], "kind": "chair"})
    assert able.ask("where", {"what": "chair"})["status"] == "seen"
    with pytest.raises(ValueError, match="no recording"):
        able.ask("survey", {})
    # Only the answer is written to the disk, and no picture ever is.
    assert {path.suffix for path in tmp_path.rglob("*") if path.is_file()} == {".json"}


def test_a_survey_of_a_recording(tmp_path):
    camera = at((3.0, 1.5, 2.8), (1.6, 0.6, 1.6))
    detector, cam = StandIn(("chair", 0.95, *CHAIR)), Camera(**camera)
    detector.camera = camera
    place = flat()
    able = Service(tmp_path, place, detector)
    jpeg = cv2.imencode(".jpg", BLANK)[1].tobytes()

    class Scan:
        answer = {"place": place.as_dict()}

        def views(self):
            one = jpeg, SIZE, np.array([LENS.focal_px / 960, 0, 0]), np.array(cam.position), \
                cam.turn()
            return [one, one]

    able.scan = Scan
    able.ask("survey", {})
    for _ in range(200):
        state = able.ask("questions", {})["survey"]
        if not state["working"]:
            break
        time.sleep(0.02)
    assert state == {"working": False, "done": 2, "of": 2, "found": 1, "asked": 0}
    assert able.ask("where", {"what": "chair"})["answers"][0]["source"] == \
        "recognised in the recording"


def test_other_weights_are_refused(tmp_path):
    (tmp_path / MODEL["file"]).write_bytes(b"something else")
    with pytest.raises(ValueError, match="not the file"):
        fetch(tmp_path)


def test_without_the_weights_it_says_how_to_get_them(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    with pytest.raises(ValueError, match="recognise --get"):
        Dfine()
