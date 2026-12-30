# SPDX-License-Identifier: Apache-2.0
"""Where a camera is on the map: from printed sheets in its picture, from known things around it,
or from the steps since it last knew. It says "lost" when it does not know.

A found position can be handed to `Memory.observe` as `camera` just as it is."""

from __future__ import annotations

import itertools
import math
import threading
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from .memory import GONE, LATELY, Memory, _alike, _area, group
from .place import Place
from .scan import corners_of, detect
from .sight import Wall, _crosses, opening_ids, walls

CORNER_PX = 0.5  # Standard error of a corner in a sharp picture. A worse fit raises it.
MAP_M, MAP_DEG = 0.01, 0.5  # Standard error of a sheet's place on the map, when not stated.
BAD_PX = 4.0  # Corners farther off than this do not fit the map.
LOST_M, LOST_DEG = 0.6, 20.0  # An answer less certain than this is no answer.
STEADY_H = 24.0  # Only stable landmarks can update a running pose.
UP_SD = 0.035  # Standard error, in radians, of the way up that an accelerometer tells.
UNLIKE = -4.0  # Things whose looks fit worse than this (a logarithm) are not taken for one.
UNKNOWN = 0.005  # Sightings per cubic metre of things nobody knows, or misread ones.
VIEW_M3 = 20.0  # The space in which a camera finds things.
AGREE = 3  # A start from nothing needs this many things: two may agree by chance after a move.
CLEAR = 0.97  # It must be this certain,
START_M = 0.25  # and known this well.
SAME_M, SAME_TURN = 0.3, 0.3  # Two answers nearer than this are one.
ODD = -3.5  # How much (a logarithm) a sighting behind a wall speaks against a position.
PAIRS, TRIES = 120, 400
RECENT, RECENT_M = 30, 0.35  # How many sightings are kept while lost, and how vague they may be.
NOTHING = {"name": None, "size": None, "tone": None, "look": None}
FEW = "Too few known things are in the picture to tell where this is."


@dataclass(frozen=True)
class Lens:
    """What a camera takes in: the size of its picture, the focal length in pixels, and how much
    the lens bends (k1, k2 as in OpenCV)."""

    size: tuple[int, int]
    focal_px: float
    k1: float = 0.0
    k2: float = 0.0

    @staticmethod
    def of(size: tuple[int, int], fov_deg: float) -> Lens:
        """From the angle across the picture, in degrees."""
        return Lens(size, size[0] / 2 / math.tan(math.radians(fov_deg) / 2))

    def matrix(self) -> np.ndarray:
        return np.array([[self.focal_px, 0, self.size[0] / 2],
                         [0, self.focal_px, self.size[1] / 2], [0, 0, 1.0]])


@dataclass
class Pose:
    at: np.ndarray
    turn: np.ndarray  # rows: right, down, forward of the camera in the place
    doubt: np.ndarray  # covariance of the position, then of small turns about x, y and z

    @property
    def sd_m(self) -> float:
        return float(np.sqrt(np.linalg.eigvalsh(self.doubt[:3, :3])[-1]))

    @property
    def sd_deg(self) -> float:
        return float(np.degrees(np.sqrt(np.linalg.eigvalsh(self.doubt[3:, 3:])[-1])))


def lost(why: str) -> dict[str, Any]:
    return {"status": "lost", "camera": None, "by": None, "used": [], "why": why}


def found(pose: Pose, by: str, used: list[Any], place: Place) -> dict[str, Any]:
    if pose.sd_m > LOST_M or pose.sd_deg > LOST_DEG:
        return lost(f"The position is only known to {pose.sd_m:.1f} m and {pose.sd_deg:.0f} "
                    "degrees.")
    room = place.room_at(*map(float, pose.at))
    return {"status": "found", "camera": {
        "position": [round(float(v), 4) for v in pose.at],
        "forward": [round(float(v), 5) for v in pose.turn[2]],
        "up": [round(float(-v), 5) for v in pose.turn[1]],
        "sd_m": round(pose.sd_m, 4), "sd_deg": round(pose.sd_deg, 3)},
        "room": room.id if room else None, "by": by, "used": used, "why": None}


def _spin(w: np.ndarray) -> np.ndarray:
    return cv2.Rodrigues(np.asarray(w, float))[0]


def _matrix(rotation: tuple[float, ...]) -> np.ndarray:
    w, x, y, z = np.array(rotation) / np.linalg.norm(rotation)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def from_sheets(place: Place, seen: dict[int, np.ndarray], lens: Lens,
                near: Pose | None = None) -> tuple[Pose | None, list[int], str]:
    """The camera's position from the corners of sheets that hang where the map says. `near` is
    an earlier guess, which settles a view that fits two positions."""
    known = {sheet.id: sheet for sheet in place.sheets}
    use = sorted(set(seen) & set(known))
    if not use:
        return None, [], ("The sheets in the picture are not on the map." if seen else
                          "No sheet is in the picture.")
    world = {n: corners_of(known[n].square_m / 2) @ _matrix(known[n].rotation).T
             + np.array(known[n].position) for n in use}
    matrix, bend = lens.matrix(), np.array([lens.k1, lens.k2, 0, 0], float)

    def fit(sheets: list[int]) -> list[tuple[float, np.ndarray, np.ndarray]]:
        points = np.concatenate([world[n] for n in sheets])
        pixels = np.concatenate([seen[n] for n in sheets])
        starts = []
        for n in sheets:  # Each sheet alone gives up to two positions. The best ones are refined.
            half = corners_of(known[n].square_m / 2)
            for r, t in zip(*cv2.solvePnPGeneric(half, seen[n], matrix, bend,
                                                 flags=cv2.SOLVEPNP_IPPE_SQUARE)[1:3],
                            strict=True):
                back = _matrix(known[n].rotation).T
                turn = _spin(r) @ back
                starts.append((cv2.Rodrigues(turn)[0], t.reshape(3, 1) - turn @ np.array(
                    known[n].position).reshape(3, 1)))
        out = []
        for r, t in starts:
            r, t = cv2.solvePnPRefineLM(points, pixels, matrix, bend, r.copy(), t.copy())
            off = cv2.projectPoints(points, r, t, matrix, bend)[0].reshape(-1, 2) - pixels
            error = float(np.sqrt((off ** 2).sum(1).mean()))
            if np.isfinite(error) and ((_spin(r) @ points.T + t)[2] > 0).all():
                out.append((error, r, t))
        out.sort(key=lambda one: one[0])
        return out

    ways = fit(use)
    if len(use) > 1 and (not ways or ways[0][0] > BAD_PX):
        # One sheet may hang elsewhere by now. Keep the largest set that agrees.
        for size in range(len(use) - 1, 0, -1):
            tries = [(w, part) for part in itertools.islice(
                itertools.combinations(use, size), 60) if (w := fit(list(part)))
                and w[0][0] < BAD_PX]
            if tries:
                if size == 1 and len(tries) > 1:
                    return None, [], "The sheets in the picture do not agree with the map."
                ways, part = min(tries, key=lambda one: one[0][0][0])
                use = list(part)
                break
    if not ways or ways[0][0] > BAD_PX:
        return None, [], "The sheets in the picture do not agree with the map."
    fits = []
    for error, r, t in ways:
        pose = _pose(error, r, t, [world[n] for n in use], [known[n] for n in use], matrix, bend)
        if pose and _possible(place, pose) and not any(
                np.linalg.norm(pose.at - other.at) < 0.05 for _, other in fits):
            fits.append((error, pose))
    if near is not None:
        fits = [(e, p) for e, p in fits if _apart(p, near) < 5]
    if not fits:
        return None, [], "The sheets put the camera where it cannot be."
    limit = max(1.0, 2.5 * fits[0][0])
    if len(fits) > 1 and fits[1][0] < limit:
        if near is None:
            return None, [], "The sheets in the picture fit two positions. Step to the side."
        fits.sort(key=lambda one: _apart(one[1], near))
    return fits[0][1], use, ""


def _pose(error: float, r: np.ndarray, t: np.ndarray, world: list[np.ndarray], sheets: list,
          matrix: np.ndarray, bend: np.ndarray) -> Pose | None:
    points, turn = np.concatenate(world), _spin(r)
    at = (-turn.T @ t).ravel()
    pull = np.zeros((2 * len(points), 6))

    def pixels(at: np.ndarray, turn: np.ndarray) -> np.ndarray:
        return cv2.projectPoints(points, cv2.Rodrigues(turn)[0], -turn @ at, matrix, bend)[
            0].ravel()

    base = pixels(at, turn)
    for i in range(6):
        step = np.zeros(6)
        step[i] = 1e-5
        pull[:, i] = (pixels(at + step[:3], turn @ _spin(step[3:]).T) - base) / 1e-5
    try:
        doubt = np.linalg.inv(pull.T @ pull) * max(CORNER_PX, error) ** 2
    except np.linalg.LinAlgError:
        return None
    # A sheet that is a little off on the map moves and turns the answer with it.
    middle = np.mean([w.mean(0) for w in world], axis=0)
    spread = max(0.15, float(np.max([np.linalg.norm(w.mean(0) - middle) for w in world])))
    off = float(np.mean([s.sd_m if s.sd_m is not None else MAP_M for s in sheets])) or 1e-4
    tilt = min(math.radians(MAP_DEG), off / spread)
    doubt[:3, :3] += np.eye(3) * (off ** 2 + (tilt * np.linalg.norm(middle - at)) ** 2)
    doubt[3:, 3:] += np.eye(3) * tilt ** 2
    return Pose(at, turn, doubt)


def _possible(place: Place, pose: Pose) -> bool:
    room = place.room_at(*map(float, pose.at))
    return room is not None and pose.at[1] < place.ground(room.level) + place.ceiling_m


def _apart(one: Pose, two: Pose) -> float:
    """How far apart two guesses are, in standard errors."""
    off = np.concatenate([one.at - two.at, _spun(two.turn, one.turn)])
    total = one.doubt + two.doubt + np.eye(6) * 1e-8
    return float(np.sqrt(off @ np.linalg.solve(total, off)))


def from_things(memory: Memory, seen: list[dict[str, Any]], now: float,
                near: Pose | None = None, up: Any = None) -> tuple[Pose | None, list[str], str]:
    """The camera's position from known things around it. `seen` has a kind, `from_camera` in
    metres and `sd_m` for each, and `size` and `tone` where known. Without an earlier guess, three
    things must agree, and only one position may explain them. `up` says which way is up for the
    camera (right, down and ahead, as an accelerometer tells it) and rules out many wrong ones."""
    with memory.lock:
        marks, known, there = [], [], []
        steady = set()
        for t in memory.things.values():
            if not t["position"] or t["gone"] or memory._there(t, now) <= GONE:
                continue
            certainty = memory._certainty(t, now)
            if certainty < LATELY:
                continue
            if memory._usual_h(t) >= STEADY_H:
                steady.add(t["id"])
            elif (near is not None or certainty < 0.8 or t["moved"]
                  or not t["last_seen"] or now - t["last_seen"] > 900):
                continue
            # A recently seen loose item can complete a triangle with two stable anchors.
            marks.append((t["id"], group(t["kind"]), np.array(t["position"]), max(0.02, t["sd_m"])))
            known.append(dict(t))
            there.append(certainty)
        place = memory.place
    seen = [one for one in seen if one.get("from_camera") is not None]
    rows = [(group(one["kind"]), np.array(one["from_camera"], float), float(one.get("sd_m", 0.05)))
            for one in seen]
    if near is not None:
        best, used = _near(near, rows, marks)
        return (best, used, "") if used else (None, [], "No known thing is in the picture.")
    if not rows or not marks:
        return None, [], FEW
    likes = np.array([[_alike(t, NOTHING | one) if row[0] == mark[1] else -100.0
                       for t, mark in zip(known, marks, strict=True)]
                      for one, row in zip(seen, rows, strict=True)])
    likes[likes < UNLIKE] = -np.inf
    if up is not None:
        up = np.array(up, float)
        up = up / np.linalg.norm(up)
    return _from_nothing(place, rows, marks, likes, np.array(there), steady,
                         [t["on"] or t["inside"] or "" for t in known],
                         [not one.get("earlier") for one in seen], up)


def _from_nothing(place: Place, rows: list, marks: list, likes: np.ndarray, there: np.ndarray,
                  steady: set[str], rests: list[str], here: list[bool], up: np.ndarray | None
                  ) -> tuple[Pose | None, list[str], str]:
    """The one position that explains the sightings clearly better than any other does, and
    better than that these are things nobody knows."""
    pairs = sorted(np.argwhere(np.isfinite(likes)).tolist(), key=lambda p: -likes[*p])[:PAIRS]
    need = 2 if up is not None else 3
    if len({i for i, _ in pairs}) < AGREE or len({j for _, j in pairs}) < AGREE:
        return None, [], FEW
    first, second = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])
    at = np.array([rows[i][1] for i in first])
    spots = np.array([marks[j][2] for j in second])
    sd = np.array([math.hypot(rows[i][2], marks[j][3]) for i, j in pairs])
    # Two pairs go together when their things lie as far apart in the picture as on the map.
    slack = 3 * np.hypot(sd[:, None], sd[None])
    gaps = np.linalg.norm(at[:, None] - at[None], axis=2)
    fits = (first[:, None] != first[None]) & (second[:, None] != second[None]) & (
        np.abs(gaps - np.linalg.norm(spots[:, None] - spots[None], axis=2)) < slack)
    if up is not None:
        rise = at @ up
        fits &= np.abs((rise[:, None] - rise[None]) - (spots[:, None, 1] - spots[None, :, 1])) < (
            slack + 3 * UP_SD * gaps)
    good = likes[first, second]
    # What it says that a known thing is in the picture: the thing may stand where it was, or have
    # been moved with its looks unchanged, or be one that nobody knows.
    looks = np.exp(np.minimum(likes, 50.0))
    tells = there * looks / ((1 - there) * looks / VIEW_M3 + UNKNOWN)
    room = max(4.0, sum(_area(r.corners()) for r in place.rooms)) * 1.5
    sets = []
    for a, b in np.argwhere(np.triu(fits)):
        if up is not None:
            sets.append((good[a] + good[b], (a, b)))
        else:
            sets += [(good[a] + good[b] + good[c], (a, b, c))
                     for c in np.flatnonzero(fits[a] & fits[b]) if c > b]
    sets.sort(key=lambda one: -one[0])
    solid = walls(place, dict.fromkeys(opening_ids(place), "open"))  # A door may be open by now.
    ways: list[tuple[float, Pose, dict[int, int]]] = []
    tried = 0
    for _, chosen in sets:
        taken = {(int(first[p]), int(second[p])) for p in chosen}
        if any(taken <= set(way.items()) for _, _, way in ways):
            continue
        tried += 1
        if tried > TRIES:
            break
        a, b = at[list(chosen)], spots[list(chosen)]
        turn = _upright(a, b, up) if up is not None else _level(a, b)
        if turn is None:
            continue
        start = Pose(b.mean(0) - turn.T @ a.mean(0), turn, np.eye(6))
        if turn[1] @ [0, -1, 0] < 0.3 or not _possible(place, start):
            continue  # Upside down, or outside every room.
        way = _explained(start, rows, marks, tells, room, up, place)
        if way and len(way[2]) >= need:
            odd = _nowhere(place, solid, way[1], [row[1] for row in rows], here)
            ways.append((way[0] + odd * ODD, *way[1:]))
    if not ways:
        return None, [], FEW
    ways.sort(key=lambda one: -one[0])
    # The chances of all other places add up. One place found twice counts once.
    places: list[tuple[float, Pose]] = []
    for score, pose, _ in ways:
        if not any(np.linalg.norm(pose.at - p.at) < SAME_M and np.linalg.norm(
                _spun(p.turn, pose.turn)) < SAME_TURN for _, p in places):
            places.append((score, pose))
    score, pose, way = ways[0]
    # Or no two things are where they were, and what fits here does so by chance.
    others = sum(math.exp(s - score) for s, _ in places[1:]) + (
        1 + float(tells.sum()) / room) * math.exp(min(50.0, -score))
    if 1 / (1 + others) < CLEAR:
        return None, [], ("The things in the picture fit more than one position." if score > 3
                          else FEW)
    if len(way) < AGREE:
        return None, [], FEW
    used = [marks[j][0] for j in way.values()]
    # Loose things on one table or tray may have been moved together, so they count as one. One of
    # which nobody knows what it stands on does not count.
    apart = {marks[j][0] if marks[j][0] in steady else rests[j] for j in way.values()} - {""}
    if len(steady.intersection(used)) < 2 and len(apart) < need:
        return None, [], "Too few things that stay in place are in the picture."
    if pose.sd_m > START_M:
        return None, [], FEW
    return pose, used, ""


def _nowhere(place: Place, solid: list[Wall], pose: Pose, offs: list[np.ndarray],
             here: list[bool]) -> int:
    """How many of the things that were seen would be outside every room or behind a wall."""
    spots = pose.at + np.array(offs) @ pose.turn
    slack = 0.1 + 2 * pose.sd_m
    inside = np.array([any((room := place.room_at(x + a, y + slack, z + b)) is not None
                           and y < place.ground(room.level) + place.ceiling_m + slack
                           for a in (-slack, 0, slack) for b in (-slack, 0, slack))
                       for x, y, z in spots])
    # A thing beside a wall may seem to be just behind it.
    way = spots - pose.at
    far = np.maximum(np.linalg.norm(way, axis=1), 1e-6)
    end = np.maximum(1 - (0.2 + slack) / far, 0.0)
    free = np.ones(len(spots), bool)
    for wall in solid:
        free &= ~_crosses(pose.at, way, end, wall)
    return int((~inside | (~free & np.array(here))).sum())


def _upright(a: np.ndarray, b: np.ndarray, up: np.ndarray) -> np.ndarray | None:
    """The turn of a camera that knows which way is up, from two things."""
    side = np.cross(up, [0.0, 0, 1] if abs(up[2]) < 0.9 else [1.0, 0, 0])
    side /= np.linalg.norm(side)
    flat = np.stack([side, up, np.cross(side, up)])  # rows: axes of a level frame
    p, q = flat @ (a[1] - a[0]), b[1] - b[0]
    if min(math.hypot(p[0], p[2]), math.hypot(q[0], q[2])) < 0.2:
        return None  # One above the other: they say nothing about the direction.
    turn = math.atan2(q[0], q[2]) - math.atan2(p[0], p[2])
    c, s = math.cos(turn), math.sin(turn)
    return (np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ flat).T


def _level(a: np.ndarray, b: np.ndarray) -> np.ndarray | None:
    # Three things in one line leave the turn about that line open.
    if np.linalg.norm(np.cross(b[1] - b[0], b[2] - b[0])) < 0.15:
        return None
    return _kabsch(a, b)


def _explained(pose: Pose, rows: list, marks: list, tells: np.ndarray, room: float,
               up: np.ndarray | None, place: Place) -> tuple[float, Pose, dict[int, int]] | None:
    """Improve a guess with everything that fits it, and tell how much better it explains the
    sightings (as a logarithm) than unknown things would."""
    offs, spots = np.array([row[1] for row in rows]), np.array([mark[2] for mark in marks])
    sd = np.hypot(np.array([row[2] for row in rows])[:, None], [mark[3] for mark in marks])
    base = np.log(tells + 1e-300) - 3 * np.log(sd * math.sqrt(2 * math.pi))
    for turn in range(4):
        reach = 6.0 if turn == 0 else 3.5  # In standard errors: wide while the guess is rough.
        far = np.linalg.norm((pose.at + offs @ pose.turn)[:, None] - spots[None], axis=2) / sd
        gain = np.where(far < reach, base - far ** 2 / 2, -np.inf)
        way: dict[int, int] = {}
        score = 0.0
        while (best := gain.max()) > 0:
            i, j = np.unravel_index(gain.argmax(), gain.shape)
            way[int(i)] = int(j)
            score += float(best)
            gain[i], gain[:, j] = -np.inf, -np.inf
        if len(way) < 2:
            return None
        info, push = np.eye(6) * 1e-3, np.zeros(6)
        for i, j in way.items():
            ray = pose.turn.T @ offs[i]
            pull = np.hstack([np.eye(3), -_skew(ray)])
            info += pull.T @ pull / sd[i, j] ** 2
            push += pull.T @ (spots[j] - pose.at - ray) / sd[i, j] ** 2
        if up is not None:
            high = pose.turn.T @ up
            pull = np.hstack([np.zeros((3, 3)), -_skew(high)])
            info += pull.T @ pull / UP_SD ** 2
            push += pull.T @ (np.array([0, 1.0, 0]) - high) / UP_SD ** 2
            score += math.log(2 / UP_SD ** 2) - float(
                np.sum((high - [0, 1, 0]) ** 2)) / 2 / UP_SD ** 2
        doubt = np.linalg.inv(info)
        # How much of all possible positions fits: a loose fit is found by chance more often.
        score += 3 * math.log(2 * math.pi) + float(np.linalg.slogdet(doubt)[1]) / 2 - math.log(
            room * 8 * math.pi ** 2)
        step = doubt @ push
        pose = Pose(pose.at + step[:3], pose.turn @ _spin(step[3:]).T, doubt)
    if pose.turn[1] @ [0, -1, 0] < 0.3 or not _possible(place, pose):
        return None
    return score, pose, way


def _kabsch(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The turn whose rows are the camera's axes, from points in both frames."""
    u, _, v = np.linalg.svd((a - a.mean(0)).T @ (b - b.mean(0)))
    keep = np.diag([1, 1, np.sign(np.linalg.det(u @ v))])
    return u @ keep @ v


def _near(start: Pose, rows: list, marks: list, loose: bool = False) -> tuple[Pose, list[str]]:
    """Improve a guess with the things that fit it."""
    pose, used, prior = start, [], np.linalg.inv(start.doubt + np.eye(6) * 1e-10)
    for _ in range(4):
        used, pull, push, taken = [], [], [], set()
        for kind, off, sd in rows:
            at = pose.at + pose.turn.T @ off
            lever = -_skew(pose.turn.T @ off)
            best = None
            for name, other, spot, wide in marks:
                if other != kind or name in taken:
                    continue
                far = spot - at
                spread = np.eye(3) * (sd ** 2 + wide ** 2)
                wander = np.hstack([np.eye(3), lever]) @ start.doubt @ np.hstack(
                    [np.eye(3), lever]).T
                # With several rivals of one kind the nearest is taken, but only a clear one.
                score = float(far @ np.linalg.solve(spread + wander, far))
                if score < 12 and (best is None or score < best[0]):
                    best = (score, name, far, math.hypot(sd, wide), lever)
            if best:
                taken.add(best[1])
                used.append(best[1])
                pull.append(np.hstack([np.eye(3), best[4]]) / best[3])
                push.append(best[2] / best[3])
        if not used:
            return start, []
        a, b = np.vstack(pull), np.concatenate(push)
        gone = np.concatenate([pose.at - start.at, _spun(start.turn, pose.turn)])
        base = prior * (0.02 if loose else 1.0)
        info = a.T @ a + base
        step = np.linalg.solve(info, a.T @ b - base @ gone)
        pose = Pose(pose.at + step[:3], pose.turn @ _spin(step[3:]).T, np.linalg.inv(info))
    keep = []
    for name in used:
        spot = next(m for m in marks if m[0] == name)
        off = min((r for r in rows if r[0] == spot[1]),
                  key=lambda r: np.linalg.norm(pose.at + pose.turn.T @ r[1] - spot[2]))
        if np.linalg.norm(pose.at + pose.turn.T @ off[1] - spot[2]) < 3.5 * math.hypot(
                off[2], spot[3]) + 0.02:
            keep.append(name)
    return pose, keep


def _skew(v: np.ndarray) -> np.ndarray:
    return np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])


class Finder:
    """Follows one camera through the place. Tell it the steps between pictures if you know them.

    `see` returns `{"status": "found" | "lost", "camera": …, "by": …, "used": …, "why": …}`."""

    def __init__(self, place: Place, lens: Lens, memory: Memory | None = None) -> None:
        self.place, self.lens, self.memory = place, lens, memory
        self.pose: Pose | None = None
        self.odd = 0
        self.recent: list[dict[str, Any]] = []  # seen while lost, from where the camera is now
        self.stepped = False
        self.lock = threading.Lock()

    def see(self, picture: np.ndarray | None = None, things: list[dict[str, Any]] | None = None,
            now: float | None = None, up: Any = None) -> dict[str, Any]:
        """Find the camera from a picture (grey, or color as OpenCV reads it), from things that a
        detector found in it, or both. `up` is the way up as the camera feels it (right, down and
        ahead): with it, a lost camera is found more often. While it is lost, what it saw adds up
        from picture to picture, as long as `step` tells how it moved between them."""
        import time

        with self.lock:
            seen: dict[int, np.ndarray] = {}
            if picture is not None:
                if (picture.shape[1], picture.shape[0]) != tuple(self.lens.size):
                    raise ValueError(f"The lens is for pictures of {self.lens.size[0]} by "
                                     f"{self.lens.size[1]}.")
                grey = picture if picture.ndim == 2 else cv2.cvtColor(
                    picture, cv2.COLOR_BGR2GRAY)
                seen = detect(grey)[0]
            pose, used, why = from_sheets(self.place, seen, self.lens, self.pose)
            if pose is None and self.pose is not None and seen:
                # The earlier guess may be the one that is wrong. Sheets alone then decide, once
                # they say the same twice.
                alone, sheets, _ = from_sheets(self.place, seen, self.lens)
                self.odd = self.odd + 1 if alone else 0
                if self.odd >= 2:
                    self.pose, pose, used = None, alone, sheets
            if pose is not None:
                self.odd, self.recent = 0, []
                self.pose = _joined(self.pose, pose)
                return found(self.pose, "sheets", used, self.place)
            if things and self.memory is not None:
                when = time.time() if now is None else now
                if self.pose is None:
                    self._gather(things)
                    pose, used, reason = from_things(self.memory, self.recent, when, up=up)
                    if pose is None and len(self.recent) > len(things):
                        pose, used, reason = from_things(self.memory, things, when, up=up)
                else:
                    pose, used, reason = from_things(self.memory, things, when, self.pose)
                if pose is not None:
                    self.pose, self.recent = pose, []
                    return found(pose, "things", used, self.place)
                why = f"{why} {reason}"
            if self.pose is None:
                return lost(why)
            answer = found(self.pose, "steps", [], self.place)
            if answer["status"] == "lost":
                self.pose, self.recent = None, []
            return answer

    def _gather(self, things: list[dict[str, Any]]) -> None:
        """Add what is in this picture to what was seen since the camera got lost."""
        if not self.stepped:
            self.recent = []  # Nobody said how the camera moved, so earlier pictures do not help.
        self.stepped = False
        earlier = list(self.recent)
        for one in things:
            if one.get("from_camera") is None:
                continue
            one = NOTHING | one | {"sd_m": float(one.get("sd_m", 0.05))}
            at, sd = np.array(one["from_camera"], float), one["sd_m"]
            same = [old for old in earlier if group(old["kind"]) == group(one["kind"])
                    and np.linalg.norm(at - old["from_camera"]) < 3 * math.hypot(sd, old["sd_m"])
                    and _alike(old, one) > UNLIKE]
            if same:
                old = min(same, key=lambda o: np.linalg.norm(at - o["from_camera"]))
                earlier.remove(old)
                share = old["sd_m"] ** 2 / (old["sd_m"] ** 2 + sd ** 2)
                old["from_camera"] = np.array(old["from_camera"]) * (1 - share) + at * share
                old["sd_m"] = max(0.01, sd * math.sqrt(share))
            else:
                self.recent.append(one | {"from_camera": at})
        self.recent = [one for one in self.recent if one["sd_m"] < RECENT_M][-RECENT:]

    def step(self, move: tuple[float, float, float] = (0, 0, 0),
             turn: tuple[float, float, float] = (0, 0, 0), sd_m: float = 0.02,
             sd_deg: float = 1.0) -> None:
        """The camera moved by `move` (metres right, down and ahead of itself), then turned by
        `turn` (degrees about its own right, down and forward axes), with these errors."""
        with self.lock:
            if self.pose is None:
                back = _spin(np.radians(np.array(turn, float))).T
                for one in self.recent:
                    far = float(np.linalg.norm(one["from_camera"]))
                    one["from_camera"] = back @ (np.array(one["from_camera"]) - move)
                    one["earlier"] = True  # A wall may stand between it and the camera by now.
                    one["sd_m"] = math.sqrt(one["sd_m"] ** 2 + sd_m ** 2 + (
                        math.radians(sd_deg) * far) ** 2)
                self.stepped = True
                return
            old = self.pose
            way = old.turn.T @ np.array(move, float)
            shift = np.eye(6)
            shift[:3, 3:] = -_skew(way)
            doubt = shift @ old.doubt @ shift.T
            doubt += np.diag([sd_m ** 2] * 3 + [math.radians(sd_deg) ** 2] * 3)
            spun = _spin(np.radians(np.array(turn, float)))
            self.pose = Pose(old.at + way, spun.T @ old.turn, doubt)

    def lose(self) -> None:
        """Forget the position, for example after the camera was carried."""
        with self.lock:
            self.pose, self.recent, self.stepped = None, [], False


def _joined(old: Pose | None, new: Pose) -> Pose:
    if old is None:
        return new
    # The same sheets give the same small error each time, so the doubt does not fall below
    # nearly that of the better guess.
    a, b = np.linalg.inv(old.doubt), np.linalg.inv(new.doubt)
    off = np.concatenate([new.at - old.at, _spun(old.turn, new.turn)])
    both = np.linalg.inv(a + b)
    step = both @ b @ off
    floor = min((old.doubt, new.doubt), key=np.trace) * 0.8
    doubt = both if np.trace(both) > np.trace(floor) else floor
    return Pose(old.at + step[:3], old.turn @ _spin(step[3:]).T, doubt)


def _spun(old: np.ndarray, new: np.ndarray) -> np.ndarray:
    """The turn, about the axes of the place, that takes one camera direction to another."""
    return -cv2.Rodrigues(old.T @ new)[0].ravel()
