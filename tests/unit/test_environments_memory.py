"""What a robot remembers about the loose things of a place, in Python and over HTTP."""

from __future__ import annotations

import base64
import json
import math
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "environments"))
sys.path.insert(0, str(ROOT / "tests" / "unit"))

from franklin_environments.memory import Memory  # noqa: E402
from franklin_environments.place import parse  # noqa: E402

T = 1_800_000_000.0
HOUR = 3600.0
TABLE = {"kind": "desk", "room": "kitchen", "x": 2.0, "y": 0, "z": 1.0, "w": 1.2, "d": 0.8,
         "h": 0.75}


def flat(**more):
    """A kitchen and a hall, with a door between them at x = 4."""
    return parse({
        "schema": "franklin.environments.place.v1", "name": "Two rooms",
        "source": "Made for a test.", "ceiling_m": 2.5,
        "rooms": [{"id": "kitchen", "name": "Kitchen", "box": [0, 0, 4, 3]},
                  {"id": "hall", "name": "Hall", "box": [4, 0, 3, 3]}],
        "openings": [{"axis": "x", "c": 4, "a": 1, "b": 1.9, "y0": 0, "y1": 2.05,
                      "kind": "need", "state": "open"}],
        "things": [TABLE], **more})


def look(memory, when, *seen, at=(2.0, 1.5, 2.8), to=(2.0, 0.8, 1.0), **view):
    forward = np.array(to, float) - at
    return memory.observe(
        time=when, camera={"position": list(at), "forward": forward.tolist(), "sd_m": 0.02,
                           "sd_deg": 0.5},
        view={"fov_deg": [70, 55], "finds": ["cup", "book", "desk"], "hit_rate": 0.8} | view,
        seen=list(seen))


def thing(kind="cup", x=2.0, y=0.8, z=1.0, size=(0.08, 0.1, 0.08), **more):
    return {"kind": kind, "position": [x, y, z], "size": list(size), **more}


def test_never_seen_not_seen_lately_and_gone_are_three_answers():
    memory = Memory(flat(), now=T)
    never = memory.where("cup", T)
    assert (never["status"], never["answers"]) == ("never seen", [])
    look(memory, T, thing())
    assert memory.where("cup", T + 60)["status"] == "seen"
    late = memory.where("cup", T + 48 * HOUR)
    assert late["status"] == "not seen lately"
    assert late["answers"][0]["position"] == [2.0, 0.8, 1.0]
    assert late["answers"][0]["certainty"] < 0.5
    # Looked for from three sides, and not there.
    for i, at in enumerate([(2.0, 1.5, 2.8), (0.8, 1.5, 2.5), (3.2, 1.5, 2.5)]):
        look(memory, T + HOUR + i, at=at)
    gone = memory.where("cup", T + HOUR + 5)
    assert gone["status"] == "gone"
    answer = gone["answers"][0]
    assert answer["position"] is None and answer["was_at"] == [2.0, 0.8, 1.0]


def test_one_missed_look_at_an_old_position_is_no_proof_of_absence():
    memory = Memory(flat(), now=T)
    look(memory, T, thing())
    look(memory, T + 6 * HOUR, at=(0.8, 1.5, 2.5))
    once = memory.where("cup", T + 6 * HOUR + 1)
    assert once["status"] == "not seen lately"
    assert once["answers"][0]["looked_and_missed"] == 1
    look(memory, T + 6 * HOUR + 2, at=(3.2, 1.5, 2.5))
    assert memory.where("cup", T + 6 * HOUR + 3)["status"] == "gone"


def test_weak_looks_do_not_add_up_to_gone_because_the_position_is_old():
    memory = Memory(flat(), now=T)
    look(memory, T, thing())
    for i, at in enumerate([(0.8, 1.5, 2.5), (3.2, 1.5, 2.5)]):
        look(memory, T + 24 * HOUR + i, at=at, hit_rate=0.7)
    assert memory.where("cup", T + 24 * HOUR + 2)["status"] == "not seen lately"
    look(memory, T + 24 * HOUR + 3, hit_rate=0.7)
    assert memory.where("cup", T + 24 * HOUR + 4)["status"] == "gone"


def test_a_small_step_far_from_a_thing_is_not_a_second_look():
    memory = Memory(flat(), now=T)
    spot = {"x": 3.5, "y": 0.8, "z": 0.5}
    look(memory, T, thing(**spot), at=(2.0, 1.5, 2.8), to=(3.5, 0.8, 0.5))
    for i, z in enumerate([2.6, 2.2]):
        look(memory, T + 6 * HOUR + i, at=(0.3, 1.5, z), to=(3.5, 0.8, 0.5),
             min_deg=0.5)
    answer = memory.where("cup", T + 6 * HOUR + 2)
    assert answer["status"] == "not seen lately"
    assert answer["answers"][0]["looked_and_missed"] == 1


def test_a_look_that_could_not_have_found_it_says_nothing():
    memory = Memory(flat(), now=T)
    look(memory, T, thing())
    looks = [dict(finds=["book"]), dict(at=(6.0, 1.5, 0.3), to=(2.0, 0.8, 0.3)),
             dict(at=(2.0, 1.5, 2.8), to=(2.0, 1.5, 9.0)), dict(min_deg=20)]
    for i, one in enumerate(looks * 3):
        look(memory, T + 10 + i, **one)
    assert memory.where("cup", T + 30)["status"] == "seen"
    assert "looked_and_missed" not in memory.where("cup", T + 30)["answers"][0]


def test_a_thing_seen_again_is_the_same_and_a_moved_one_keeps_its_history():
    memory = Memory(flat(), now=T)
    first = look(memory, T, thing(tone=(200, 30, 30)))["seen"][0]
    again = look(memory, T + 1, thing(x=2.02, tone=(195, 33, 30)))["seen"][0]
    assert (first["how"], again["how"], again["id"]) == ("new", "same", first["id"])
    for i, at in enumerate([(2.0, 1.5, 2.8), (0.8, 1.5, 2.5), (3.2, 1.5, 2.5)]):
        look(memory, T + HOUR + i, at=at)
    look(memory, T + HOUR + 9, thing(x=5.5, y=0.05, tone=(200, 30, 30)), at=(6.5, 1.5, 2.5),
         to=(5.5, 0, 1))
    cups = memory.where("cup", T + HOUR + 10)["answers"]
    assert len(cups) == 1
    assert cups[0]["id"] == first["id"] and cups[0]["room"] == "hall"
    assert cups[0]["moves"][-1]["from"][0] == pytest.approx(2.0, abs=0.05)
    assert any(one["what"] == "moved" for one in memory.changes(T + 60)["changes"])
    assert memory.changes(T + 2 * HOUR)["changes"] == []


def test_two_cups_side_by_side_stay_two():
    memory = Memory(flat(), now=T)
    for i in range(5):
        look(memory, T + i, thing(x=1.8), thing(x=2.2))
    assert len(memory.where("cup", T + 6)["answers"]) == 2


def test_a_cup_gets_uncertain_faster_than_a_table():
    memory = Memory(flat(), now=T)
    look(memory, T, thing())
    later = T + 24 * HOUR
    cup = memory.where("cup", later)["answers"][0]
    table = memory.where("desk", later)["answers"][0]
    assert cup["certainty"] < 0.3 < 0.8 < table["certainty"]
    assert cup["on"] == table["id"]


def test_facts_have_a_source_or_are_listed_as_missing():
    memory = Memory(flat(), now=T)
    key = look(memory, T, thing(facts={"hot": True}))["seen"][0]["id"]
    memory.tell(id=key, facts={"fragile": True}, now=T)
    look(memory, T + 1, thing(facts={"fragile": False}))
    cup = memory.where(key, T + 2)["answers"][0]
    assert cup["facts"]["fragile"] == {"value": True, "source": "person", "age_s": 2.0}
    assert set(cup["missing"]) == {"weight_kg", "sharp", "holds_liquid", "may_move",
                                   "may_discard"}
    assert "hot" in memory.where(key, T + 5 * HOUR)["answers"][0]["missing"]
    with pytest.raises(ValueError, match="unknown fact"):
        memory.tell(id=key, facts={"tasty": True})
    with pytest.raises(ValueError, match="true or false"):
        memory.tell(id=key, facts={"sharp": 1})


def test_told_of_but_never_seen():
    memory = Memory(flat(), now=T)
    told = memory.tell("cup", name="Blue cup", now=T)
    assert told["status"] == "never seen" and told["position"] is None
    assert memory.where("blue cup", T)["status"] == "never seen"


def test_near_and_wrong_input():
    memory = Memory(flat(), now=T)
    look(memory, T, thing(), thing("book", x=2.4, size=(0.15, 0.03, 0.2)))
    near = memory.near("cup", 0.5, T)
    assert [one["kind"] for one in near["things"]] == ["book", "desk"]
    for bad in ({"seen": [{"kind": "cup"}]}, {"doors": [{"id": "gate", "state": "open"}]},
                {"seen": [{"kind": "cup", "from_camera": [0, 0, 1]}]},
                {"seen": [{"kind": "cup", "position": [0, 0, 0], "id": "cup-9"}]},
                {"colour": 1}):
        with pytest.raises(ValueError):
            memory.observe(time=T, **bad)
    with pytest.raises(ValueError, match="nobody knows"):
        memory.near("unicorn")


def test_the_file_is_private_and_comes_back(tmp_path):
    path = tmp_path / "home" / "memory.json"
    memory = Memory(flat(), path, now=T)
    look(memory, T, thing())
    memory.save()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    again = Memory(flat(), path)
    assert again.where("cup", T + 9) == memory.where("cup", T + 9)
    path.write_text('{"schema": "other"}')
    with pytest.raises(ValueError, match="not a memory"):
        Memory(flat(), path)
    memory.forget()
    assert memory.where("cup", T)["status"] == "never seen"
    assert "cup" not in path.read_text()


def test_the_way_through_the_door_and_the_narrow_way():
    memory = Memory(flat(), now=T)
    space = memory.space(now=T)
    way = space.route([1, 0, 2.5], [6, 0, 1.5], 0.5)
    assert way["status"] == "found" and [d["id"] for d in way["doors"]] == ["door-1"]
    assert way["narrowest_m"] >= 0.5
    assert space.route([1, 0, 2.5], [6, 0, 1.5], 1.2)["status"] == "blocked"
    memory.observe(time=T, doors=[{"id": "door-1", "state": "closed"}])
    shut = memory.space(now=T).route([1, 0, 2.5], [6, 0, 1.5], 0.5)
    assert shut["status"] == "blocked" and [d["id"] for d in shut["doors"]] == ["door-1"]
    memory.observe(time=T + 1, doors=[{"id": "door-1", "state": "open"}], seen=[
        thing("box", x=4.4, y=0.3, z=1.45, size=(0.5, 0.6, 0.9))])
    full = memory.space(now=T + 1).route([1, 0, 2.5], [6, 0, 1.5], 0.5)
    assert full["status"] == "blocked" and "box-1" in json.dumps(full["in_the_way"])


def test_free_floor_leaves_out_the_table():
    memory = Memory(flat(), now=T)
    level = memory.space(now=T).floor()["levels"][0]
    assert 17 < level["free_m2"] < 21 - 0.9
    x, z = level["corner"]
    cell = memory.space(now=T).floor()["cell_m"]
    row, column = int((1.0 - z) / cell), int((2.0 - x) / cell)
    assert level["rows"][row][column] == "#"


def test_the_summary_is_short_and_says_how_old_and_how_sure():
    memory = Memory(flat(), now=T)
    look(memory, T, *(thing(x=0.3 + 0.35 * i, z=2.0, y=0.05) for i in range(10)))
    text = memory.summary(now=T + HOUR)
    assert "cup" in text and "%" in text and "60 min ago" in text
    short = memory.summary(most=300, now=T + HOUR)
    assert len(short) <= 300 and "more" in short
    assert "cup" not in memory.summary(room="hall", now=T + HOUR)


def picture(place, at, turn, size=(960, 720), fov=70):
    """The sheets of a place as a camera sees them, on a grey ground."""
    cv2 = pytest.importorskip("cv2")
    from franklin_environments.locate import Lens, _matrix
    from franklin_environments.scan import _CODES, corners_of

    lens = Lens.of(size, fov)
    out = np.full((size[1], size[0]), 128, np.uint8)
    for sheet in place.sheets:
        art = cv2.aruco.generateImageMarker(_CODES, sheet.id, 320)
        art = cv2.copyMakeBorder(art, *[art.shape[0] // 8] * 4, cv2.BORDER_CONSTANT, value=255)
        half = sheet.square_m / 2 * 1.25
        world = corners_of(half) @ _matrix(sheet.rotation).T + np.array(sheet.position)
        seen = (world - at) @ turn.T
        if (seen[:, 2] < 0.1).any():
            continue
        pixels = (seen @ lens.matrix().T)
        pixels = (pixels[:, :2] / pixels[:, 2:]).astype(np.float32)
        n = art.shape[0]
        warp = cv2.getPerspectiveTransform(
            np.array([[0, 0], [n, 0], [n, n], [0, n]], np.float32) - 0.5, pixels)
        shown = cv2.warpPerspective(art, warp, size, flags=cv2.INTER_AREA)
        mask = cv2.warpPerspective(np.full_like(art, 255), warp, size)
        out[mask > 127] = shown[mask > 127]
    return cv2.GaussianBlur(out, (3, 3), 0), lens


def with_sheets():
    return flat(sheets=[
        {"id": 1, "square_m": 0.15, "position": [1.5, 1.5, 0.06], "rotation": [1, 0, 0, 0]},
        {"id": 2, "square_m": 0.15, "position": [2.4, 1.3, 0.06], "rotation": [1, 0, 0, 0]}])


def test_a_camera_finds_itself_by_the_sheets_and_says_when_it_is_lost():
    pytest.importorskip("cv2")
    from franklin_environments.locate import Finder

    place = with_sheets()
    at = np.array([2.6, 1.4, 2.3])
    ahead = np.array([1.9, 1.4, 0.0]) - at
    ahead /= np.linalg.norm(ahead)
    right = np.cross(ahead, [0, 1, 0])
    turn = np.stack([right, np.cross(ahead, right), ahead])
    shot, lens = picture(place, at, turn)
    finder = Finder(place, lens)
    blank = finder.see(np.full_like(shot, 128))
    assert blank["status"] == "lost" and blank["camera"] is None and blank["why"]
    found = finder.see(shot)
    assert found["status"] == "found" and found["room"] == "kitchen"
    camera = found["camera"]
    off = math.dist(camera["position"], at)
    assert off < 0.05 and off < 4 * camera["sd_m"]
    finder.step((0, 0, 0.5), sd_m=0.05)
    on = finder.see(np.full_like(shot, 128))
    assert on["by"] == "steps" and on["camera"]["sd_m"] > camera["sd_m"]
    for _ in range(40):
        finder.step((0, 0, 0), sd_m=0.2)
    assert finder.see(np.full_like(shot, 128))["status"] == "lost"


@pytest.fixture
def served(tmp_path):
    pytest.importorskip("mujoco")
    from franklin_environments.server import make
    from test_environments_server import caller

    server = make(with_sheets(), 0, None, tmp_path)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ask = caller(server.server_address[1])

    def post(what, body, **headers):
        answer, data = ask("POST", f"/api/memory/{what}", json.dumps(body), **headers)
        return answer.status, json.loads(data)

    yield server, post
    server.RequestHandlerClass.access.stop()
    server.shutdown()
    server.server_close()


def test_the_same_over_http(served, tmp_path):
    _, post = served
    now = time.time()
    status, made = post("observe", {"time": now, "seen": [thing()]})
    assert status == 200 and made["seen"][0] == {"id": "cup-1", "how": "new", "same": 0.0}
    assert post("where", {"what": "cup"})[1]["status"] == "seen"
    assert post("near", {"spot": [2, 0.8, 1], "within_m": 0.5})[1]["things"][0]["id"] == "cup-1"
    assert len(post("changes", {"since": now - 1})[1]["changes"]) == 1
    assert "cup" in post("summary", {})[1]["text"]
    assert post("route", {"start": [1, 0, 2.5], "to": "hall", "width_m": 0.5})[1][
        "status"] == "found"
    assert post("floor", {"width_m": 0.5})[1]["levels"]
    assert post("tell", {"id": "cup-1", "facts": {"fragile": True}})[1]["facts"]["fragile"][
        "source"] == "person"
    assert [p.stat().st_mode & 0o777 for p in tmp_path.glob("memory-*.json")] == [0o600]
    assert post("forget", {})[0] == 400
    assert post("forget", {"what": "cup-1"})[1] == {"forgotten": 1}


def test_http_finds_the_camera(served):
    cv2 = pytest.importorskip("cv2")
    _, post = served
    at = np.array([1.9, 1.4, 2.4])
    turn = np.array([[1, 0, 0], [0, -1, 0], [0, 0, -1.0]])
    shot, _ = picture(with_sheets(), at, turn)
    coded = base64.b64encode(cv2.imencode(".png", shot)[1].tobytes()).decode()
    status, told = post("locate", {"picture": coded, "fov_deg": 70})
    assert status == 200 and told["status"] == "found"
    assert math.dist(told["camera"]["position"], at) < 0.05
    assert post("observe", {"time": time.time(), "camera": told["camera"], "seen": [
        {"kind": "cup", "from_camera": [0, 0.3, 1.2]}]})[0] == 200


def test_replacement_at_the_same_spot_keeps_its_own_identity():
    memory = Memory(flat(), now=T)
    bowl = thing("bowl", size=(0.17, 0.07, 0.17), tone=(230, 220, 190))
    for step in range(10):
        memory.observe(time=T + step, seen=[bowl])
    old = memory.where("bowl", T + 10)["answers"][0]["id"]
    memory.tell(id=old, facts={"fragile": True}, now=T + 10)
    cup = thing("cup", size=(0.09, 0.10, 0.09), tone=(230, 225, 210))
    for step in range(5):
        seen = memory.observe(time=T + 3 * HOUR + step, seen=[cup])["seen"][0]
        assert seen["id"] != old
    current = memory.where("cup", T + 3 * HOUR + 5)["answers"]
    assert len(current) == 1 and "fragile" not in current[0]["facts"]
    assert memory.where(old, T + 3 * HOUR + 5)["status"] == "not seen lately"


@pytest.mark.parametrize("kind", ["remote", "cup"])
def test_long_track_cannot_keep_an_unseen_portable_object_fresh(kind):
    memory = Memory(flat(), now=T)
    for when in [T, T + 24 * HOUR]:
        memory.observe(time=when, seen=[thing(kind)])
    assert memory.where(kind, T + 24 * HOUR)["status"] == "seen"
    answer = memory.where(kind, T + 27 * HOUR)
    assert answer["status"] == "not seen lately"
    assert answer["answers"][0]["certainty"] < 0.5


def test_one_look_elsewhere_does_not_make_a_new_spot_sure():
    memory = Memory(flat(), now=T)
    looks = {"kind": "cup", "size": [0.09, 0.1, 0.09], "tone": [200, 40, 40]}
    for step in range(3):
        memory.observe(time=T + step, seen=[{"position": [1, 0.8, 1], **looks}])
    told = memory.observe(time=T + 9 * HOUR, seen=[
        {"position": [6, 0.05, 2], "sure": 0.4, **looks}])
    assert told["seen"][0]["how"] == "moved"
    answer = memory.where("cup", now=T + 9 * HOUR)
    assert answer["status"] == "not seen lately" and answer["answers"][0]["certainty"] < 0.4


def test_a_thing_named_wrongly_once_is_told_apart_from_the_one_it_was_taken_for():
    memory = Memory(flat(), now=T)
    looks = {"size": [0.17, 0.07, 0.17], "tone": [220, 215, 190]}
    bowl = memory.observe(time=T, seen=[{"kind": "bowl", "position": [1, 0.8, 1], **looks}]
                          )["seen"][0]["id"]
    small = {"position": [6, 0.05, 2], "size": [0.13, 0.09, 0.13], "tone": [215, 210, 200]}
    first = memory.observe(time=T + 9 * HOUR, seen=[{"kind": "bowl", **small}])["seen"][0]
    assert (first["id"], first["how"]) == (bowl, "moved")
    for step in range(1, 5):
        told = memory.observe(time=T + 9 * HOUR + step, seen=[{"kind": "cup", **small}])
    cup = told["seen"][0]["id"]
    assert cup != bowl and memory.where("cup", now=T + 10 * HOUR)["answers"][0]["id"] == cup
    old = memory.where(bowl, now=T + 10 * HOUR)["answers"][0]
    assert old["position"] == [1, 0.8, 1] and old["moves"] == [] and old["age_s"] == 10 * HOUR
    assert [c["what"] for c in memory.changes(T + HOUR)["changes"]] == [
        "moved", "new", "corrected"]


def test_http_refuses_what_it_cannot_read(served):
    _, post = served
    assert post("observe", {"time": time.time() + 3600})[0] == 400
    assert post("where", {})[0] == 400
    assert post("where", {"what": 3})[0] == 400
    assert post("near", {"spot": [1, 2]})[0] == 400
    assert post("locate", {"picture": "??", "fov_deg": 70})[0] == 400
    assert post("route", {"start": [1, 0, 1], "to": "attic", "width_m": 0.5})[0] == 400
    assert post("steal", {})[0] == 404


def test_the_list_of_belongings_never_reaches_an_open_address(served, tmp_path):
    from franklin_environments.server import make, serve

    server, post = served
    access = server.RequestHandlerClass.access
    with pytest.raises(ValueError, match="private"):
        access.name("https://open.example.org", anyone=True)
    with pytest.raises(ValueError, match="private"):
        serve(flat(), 0, anyone=["https://open.example.org"], memory=tmp_path)
    access.name("https://mine.example.org")
    assert post("where", {"what": "cup"}, Host="mine.example.org")[0] == 401
    assert post("where", {"what": "cup"}, Host="mine.example.org",
                X_Franklin_Code=access.code)[0] == 200
    assert post("where", {"what": "cup"}, Host="evil.example.org")[0] == 403
    bare = make(flat(), 0)
    try:
        assert bare.RequestHandlerClass.access.memory is None
    finally:
        bare.server_close()


WHITE, RED = (240, 240, 240), (200, 30, 30)


def after_a_move(tone, path=None):
    """Two cups on the table. One of them is then found in the hall."""
    memory = Memory(flat(), path, now=T)
    pair = (thing(x=1.6, tone=WHITE), thing(x=2.4, tone=tone))
    made = look(memory, T, *pair)["seen"]
    for i, at in enumerate([(2.0, 1.5, 2.8), (0.8, 1.5, 2.5), (3.2, 1.5, 2.5)]):
        look(memory, T + 6 * HOUR + i, pair[0], at=at)
    found = look(memory, T + 6 * HOUR + 9, thing(x=5.5, y=0.05, tone=tone), at=(6.5, 1.5, 2.5),
                 to=(5.5, 0, 1))["seen"][0]
    return memory, made[0]["id"], found["id"]


def swapped(memory, key):
    return memory.where(key, T + 7 * HOUR)["answers"][0].get("may_be_swapped_with")


def test_after_a_move_two_things_that_look_the_same_may_be_swapped():
    memory, still, moved = after_a_move(WHITE)
    assert swapped(memory, still) == [moved] and swapped(memory, moved) == [still]
    assert "may be swapped" in memory.summary(now=T + 7 * HOUR)
    # Their looks tell a white and a red one apart.
    memory, still, moved = after_a_move(RED)
    assert swapped(memory, still) is None and swapped(memory, moved) is None


def test_two_that_look_the_same_and_never_moved_are_not_swapped():
    memory = Memory(flat(), now=T)
    for i in range(4):
        made = look(memory, T + i, thing(x=1.6, tone=WHITE), thing(x=2.4, tone=WHITE))["seen"]
    assert [swapped(memory, one["id"]) for one in made] == [None, None]


def test_a_possible_swap_is_kept_until_a_person_settles_it(tmp_path):
    memory, still, moved = after_a_move(WHITE, tmp_path / "memory.json")
    memory.save()
    again = Memory(flat(), tmp_path / "memory.json", now=T + 7 * HOUR)
    assert swapped(again, still) == [moved]
    again.tell(id=moved, facts={"fragile": True}, now=T + 7 * HOUR)
    assert swapped(again, still) == [moved]  # That does not say which one it is.
    again.tell(id=moved, name="Guest cup", now=T + 7 * HOUR)
    assert swapped(again, still) is None and swapped(again, moved) is None
    memory.forget(moved)
    assert swapped(memory, still) is None
