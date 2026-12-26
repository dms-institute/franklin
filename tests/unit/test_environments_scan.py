"""Rooms measured from pictures of printed sheets, checked against made-up rooms of known size."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
pytest.importorskip("mujoco")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "environments"))

from franklin_environments import scan as s  # noqa: E402
from franklin_environments.place import parse  # noqa: E402

HIGH, WALL = 2.5, 0.1
# Inner faces: x0, z0, x1, z1. The rooms share a wall 10 cm thick with a doorway in it.
ROOMS = {"kitchen": (0, 0, 4.2, 3.1), "bed": (4.3, 0, 7.5, 3.1)}
PAINT = {"kitchen": (200, 214, 190), "bed": (170, 188, 214)}
DOOR = (1.0, 1.9)
F, SIZE, BEND = 1390.0, (1920, 1440), (0.06, -0.05)


def hang(rng):
    """Two sheets on each long wall, one on the others, one on the floor. Hung a bit crooked."""
    out, n = {}, 1

    def put(at, normal, up, number=None):
        nonlocal n
        normal, up = np.array(normal, float), np.array(up, float)
        turn = np.stack([np.cross(up, normal), up, normal], 1)
        tilt = np.radians(rng.uniform(-3, 3))
        spin = np.array([[np.cos(tilt), -np.sin(tilt), 0], [np.sin(tilt), np.cos(tilt), 0],
                         [0, 0, 1]])
        out[number or n] = (turn @ spin, np.array(at, float))
        n += number is None

    for i, (x0, z0, x1, z1) in enumerate(ROOMS.values()):
        for share in (0.28, 0.72):
            put([x0 + (x1 - x0) * share, 1.5, z0], [0, 0, 1], [0, 1, 0])
            put([x0 + (x1 - x0) * share, 1.4, z1], [0, 0, -1], [0, 1, 0])
        put([x0, 1.45, z0 + 2.4], [1, 0, 0], [0, 1, 0])
        put([x1, 1.55, z0 + 2.4], [-1, 0, 0], [0, 1, 0])
        put([x0 + 1.2, 0, z0 + 1.5], [0, 1, 0], [0, 0, -1], s.FLOOR + i)
    return out


def camera(eye, look):
    way = np.array(look, float) - eye
    way /= np.linalg.norm(way)
    side = np.cross(way, [0, 1, 0])
    side /= np.linalg.norm(side)
    r = np.stack([side, np.cross(way, side), way])
    return r, -r @ np.array(eye, float)


def shoot(r, t, points):
    p = np.asarray(points, float) @ r.T + t
    xy = p[:, :2] / p[:, 2:]
    r2 = (xy ** 2).sum(1, keepdims=True)
    return F * xy * (1 + BEND[0] * r2 + BEND[1] * r2 ** 2) + np.array(SIZE) / 2, p[:, 2]


def blocked(eye, at):
    """The shared wall hides the other room, except through the doorway."""
    if (eye[0] < 4.25) == (at[0] < 4.25):
        return False
    share = (4.25 - eye[0]) / (at[0] - eye[0])
    z, y = eye[2] + share * (at[2] - eye[2]), eye[1] + share * (at[1] - eye[1])
    return not (DOOR[0] + 0.1 < z < DOOR[1] - 0.1 and y < 2)


def tour(rng, sheets):
    views = []
    for room, (x0, z0, x1, z1) in ROOMS.items():
        cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
        for turn in np.linspace(0, 2 * np.pi, 16, endpoint=False):
            eye = [cx - 0.9 * np.cos(turn), rng.uniform(1.3, 1.7), cz - 0.7 * np.sin(turn)]
            views.append((room, eye, [cx + 2 * np.cos(turn), rng.uniform(0.6, 1.4),
                                      cz + 2 * np.sin(turn)]))
    views += [("kitchen", [2.0, 1.5, z], [5.8, 1.3, 1.5 + (1.5 - z)]) for z in (0.9, 1.4, 1.9)]
    views += [("bed", [6.4, 1.5, z], [2.5, 1.3, 1.5 + (1.5 - z)]) for z in (1.0, 1.5, 2.0)]
    views += [("kitchen", [3.0, 1.4, 2.7], [1.6, 1.9, 0])]
    box = s.corners_of(s.SQUARE_M / 2)
    for room, eye, look in views:
        r, t = camera(eye, look)
        seen = {}
        for n, (turn, at) in sheets.items():
            corners = box @ turn.T + at
            if (np.array(eye) - at) @ turn[:, 2] < 0.15 or blocked(eye, at):
                continue
            pixels, deep = shoot(r, t, corners)
            inside = ((pixels > 4) & (pixels < np.array(SIZE) - 4)).all()
            # Far outside the picture the lens formula folds back into it.
            p = corners @ r.T + t
            inside &= (np.abs(p[:, :2]) < 0.8 * p[:, 2:]).all()
            if (deep > 0.2).all() and inside and cv2.contourArea(
                    pixels.astype(np.float32)) > 400:
                seen[n] = pixels
        yield room, r, t, seen


def scan_of(seed=1, noise=0.3):
    rng = np.random.default_rng(seed)
    sheets, made, cams = hang(rng), s.Scan(), {}
    made.set({"name": "Test flat", "rooms": [
        {"id": "kitchen", "name": "Kitchen", "use": "kitchen"},
        {"id": "bed", "name": "Bedroom", "use": "bed"}]})
    for room, r, t, seen in tour(rng, sheets):
        seen = {n: at + rng.normal(0, noise, at.shape) for n, at in seen.items()}
        made.photos[made.next] = s.Photo(made.next, room, "test", SIZE, seen, b"")
        cams[made.next] = (r, t)
        made.next += 1
    return made, cams


def tap(made, cams, point, toward=None):
    """The picture that shows this point, and where in it."""
    for n, (r, t) in cams.items():
        eye = -r.T @ t
        pixels, deep = shoot(r, t, [point])
        if deep[0] > 0.3 and ((pixels > 0) & (pixels < SIZE)).all() \
                and not blocked(eye, point) and (toward is None or n == toward):
            return n, (pixels[0] / SIZE).tolist()
    raise AssertionError("no picture shows it")


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_two_rooms_come_out_at_their_true_size(seed):
    made, _ = scan_of(seed)
    answer = made.build()
    assert answer["place"], answer["notes"]
    place = parse(answer["place"])
    for room, (x0, z0, x1, z1) in ROOMS.items():
        # The plan may come out turned by a quarter. Its own doubt has to cover the true size.
        found = list(zip(answer["inside"][room], answer["doubt"][room], strict=True))
        fits = [all(abs(size - true) < max(0.03, 1.6 * doubt) and doubt < 0.12
                    for (size, doubt), true in zip(found, want, strict=True))
                for want in ((x1 - x0, z1 - z0), (z1 - z0, x1 - x0))]
        assert any(fits), found
    # The two rooms meet at one shared wall.
    a, b = (room.box for room in place.rooms)
    ends = {round(v, 2) for v in (a[0], a[0] + a[2], a[1], a[1] + a[3])}
    assert ends & {round(v, 2) for v in (b[0], b[0] + b[2], b[1], b[1] + b[3])}
    assert answer["error_px"] < 1


def test_taps_become_doors_parts_and_a_ceiling():
    made, cams = scan_of()
    marks = []
    for n in cams:
        try:
            ends = [tap(made, cams, p, n)[1] for p in ([4.2, 2.02, DOOR[0]], [4.2, 0, DOOR[1]])]
        except AssertionError:
            continue
        if made.photos[n].room == "kitchen":
            marks.append({"photo": n, "kind": "door", "points": ends})
            break
    n, at = tap(made, cams, [2.0, HIGH, 0])
    marks.append({"photo": n, "kind": "ceiling", "points": [at]})
    n, at = tap(made, cams, [1.0, 0.35, 0])
    marks.append({"photo": n, "kind": "part", "points": [at], "part": "outlet"})
    made.mark(marks)
    answer = made.build()
    place = parse(answer["place"])
    assert place.ceiling_m == pytest.approx(HIGH, abs=0.05)
    (door,) = place.openings
    assert door.kind == "need"
    assert door.b - door.a == pytest.approx(DOOR[1] - DOOR[0], abs=0.04)
    assert (door.y0, door.y1) == (0, pytest.approx(2.02, abs=0.05))
    (outlet,) = place.parts
    assert outlet.room == "kitchen"
    high = float(outlet.detail.split()[0])
    assert high == pytest.approx(0.35, abs=0.05)


def test_what_is_missing_is_said_in_words():
    made, _ = scan_of()
    for photo in made.photos.values():
        for sheet in (5, 181, 182):  # The kitchen's left wall and both sheets on the floor.
            photo.seen.pop(sheet, None)
    answer = made.build()
    assert answer["place"] is None
    said = " ".join(answer["notes"])
    assert "Kitchen needs a sheet on the wall facing sheet 6" in said
    assert "flat on the floor" in said
    assert s.Scan().build()["place"] is None


def test_a_drawn_picture_is_read_with_its_colors():
    """Sheets are drawn into a picture, saved as JPEG and found again."""
    image = np.full((1440, 1920, 3), (140, 190, 160), np.uint8)  # blue, green, red
    want = {}
    for n, x in ((7, 200), (12, 1100)):
        cells = cv2.aruco.generateImageMarker(s._CODES, n, 400)
        sheet = np.full((800, 560), 250, np.uint8)
        sheet[200:600, 80:480] = cells
        corners = np.array([[x, 300], [x + 500, 340], [x + 490, 1000], [x + 15, 1060]], np.float32)
        h = cv2.getPerspectiveTransform(
            np.array([[0, 0], [560, 0], [560, 800], [0, 800]], np.float32), corners)
        paper = cv2.warpPerspective(sheet, h, (1920, 1440))
        mask = cv2.warpPerspective(np.full_like(sheet, 255), h, (1920, 1440)) > 127
        image[mask] = paper[mask][:, None]
        want[n] = cv2.perspectiveTransform(
            np.array([[[80, 200], [480, 200], [480, 600], [80, 600]]], np.float32), h)[0]
    # A yellowish lamp changes the wall and the paper alike.
    image = (image * np.array([0.7, 0.85, 0.95])).astype(np.uint8)
    jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
    made = s.Scan()
    made.set({"rooms": [{"id": "a", "name": "A"}]})
    answer = made.add(jpeg, "a", "photo")
    assert answer["kept"] and {one["id"] for one in answer["sheets"]} == {7, 12}
    for one in answer["sheets"]:
        assert np.abs(np.array(one["corners"]) * (1920, 1440) - want[one["id"]]).max() < 2.5
    tone = np.array(made.photos[1].tones[7]) ** (1 / 2.2) * 255
    assert tone == pytest.approx([154, 183, 135], abs=14)
    # The same view again, from a live camera, is not kept twice.
    assert not made.add(jpeg, "a", "photo", live=True)["kept"]


def test_bad_pictures_and_marks_are_refused():
    made = s.Scan()
    made.set({"rooms": [{"id": "a", "name": "A"}]})
    big = cv2.imencode(".jpg", np.zeros((40, 2400, 3), np.uint8))[1].tobytes()
    for jpeg in (b"", b"\xff\xd8junk", b"\x89PNG", big):
        with pytest.raises(ValueError):
            made.add(jpeg, "a", "photo")
    for marks in ({}, [{}], [{"photo": 9, "kind": "door", "points": [[0, 0], [1, 1]]}]):
        with pytest.raises(ValueError):
            made.mark(marks)
    with pytest.raises(ValueError):
        made.set({"square_mm": 3})


def test_the_sheets_tell_the_rooms():
    """Nothing is chosen by hand: the numbers printed for a room name it."""
    assert [s.group(n) for n in (1, 6, 7, 12, 180, 181, 182, 200)] == [1, 1, 2, 2, 30, 1, 2, 20]
    made, _ = scan_of(2)
    rooms, made.rooms = [p.room for p in made.photos.values()], []
    for photo in made.photos.values():
        photo.room = made._told(photo.seen)
        made._open(photo.seen)
    same = sum(p.room == {"kitchen": "room-1", "bed": "room-2"}[was]
               for p, was in zip(made.photos.values(), rooms, strict=True))
    assert same > 0.8 * len(rooms)  # The rest look into the other room through the doorway.
    assert [room["name"] for room in made.rooms] == ["Room 1", "Room 2"]
    assert [room["sheets"] for room in made.state()["rooms"]] == [
        [*range(1, 7), 181], [*range(7, 13), 182]]
    answer = made.build()
    assert answer["place"], answer["notes"]
    for room, want in (("room-1", (4.2, 3.1)), ("room-2", (3.2, 3.1))):
        assert sorted(answer["inside"][room]) == pytest.approx(sorted(want), abs=0.05)


def _jpeg(*sheets):
    image = np.full((720, 1280), 255, np.uint8)
    for i, n in enumerate(sheets):
        image[200:500, 100 + 400 * i:400 + 400 * i] = cv2.aruco.generateImageMarker(
            s._CODES, n, 300)
    return cv2.imencode(".jpg", image)[1].tobytes()


def test_recording_needs_no_room():
    made = s.Scan()
    assert not made.add(_jpeg(), s.AUTO, "live", live=True)["kept"]
    assert made.state()["rooms"] == []
    assert made.add(_jpeg(8, 9, 3), s.AUTO, "live", live=True)["kept"]
    assert not made.add(_jpeg(8, 9, 3), s.AUTO, "live", live=True)["kept"]
    state = made.state()
    assert state["photos"][0]["room"] == "room-2"
    assert [(room["name"], room["sheets"]) for room in state["rooms"]] == [
        ("Room 1", [3]), ("Room 2", [8, 9])]
    # A name given meanwhile stays, and a scan with rooms chosen by hand is left alone.
    made.set({"rooms": [{"id": "room-1", "name": "Hall"}, {"id": "room-2", "name": "Den"}]})
    made.add(_jpeg(13, 14), s.AUTO, "live", live=True)
    assert [room["name"] for room in made.state()["rooms"]] == ["Hall", "Den", "Room 3"]
    made.clear()
    made.set({"rooms": [{"id": "a", "name": "A"}]})
    made.add(_jpeg(1, 2), "a", "photo")
    with pytest.raises(ValueError, match="by hand"):
        made.add(_jpeg(1, 2), s.AUTO, "live", live=True)
