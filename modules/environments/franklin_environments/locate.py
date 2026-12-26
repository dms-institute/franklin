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

from .memory import GONE, LATELY, Memory, group
from .place import Place
from .scan import corners_of, detect

CORNER_PX = 0.5  # Standard error of a corner in a sharp picture. A worse fit raises it.
MAP_M, MAP_DEG = 0.01, 0.5  # Standard error of a sheet's place on the map, when not stated.
BAD_PX = 4.0  # Corners farther off than this do not fit the map.
LOST_M, LOST_DEG = 0.6, 20.0  # An answer less certain than this is no answer.
STEADY_H = 24.0  # Things that move more often than this are no landmarks.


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
                near: Pose | None = None) -> tuple[Pose | None, list[str], str]:
    """The camera's position from known things around it. `seen` has a kind, `from_camera` in
    metres and `sd_m` for each. Without an earlier guess, three things must agree, and only one
    position may explain them."""
    with memory.lock:
        marks = [(t["id"], group(t["kind"]), np.array(t["position"]), max(0.02, t["sd_m"]))
                 for t in memory.things.values()
                 if t["position"] and not t["gone"] and memory._certainty(t, now) >= LATELY
                 and memory._usual_h(t) >= STEADY_H and memory._there(t, now) > GONE]
        place = memory.place
    rows = [(group(one["kind"]), np.array(one["from_camera"], float), float(one.get("sd_m", 0.05)))
            for one in seen if one.get("from_camera") is not None]
    pairs = [(i, j) for i, (kind, _, _) in enumerate(rows)
             for j, mark in enumerate(marks) if mark[1] == kind]
    if near is not None:
        best, used = _near(near, rows, marks)
        return (best, used, "") if used else (None, [], "No known thing is in the picture.")
    best: tuple[int, float, Pose | None, list] = (0, 1e9, None, [])
    rivals: list[tuple[int, np.ndarray]] = []
    if len(pairs) > 60:
        pairs = pairs[:60]
    for three in itertools.combinations(pairs, 3):
        if len({i for i, _ in three}) < 3 or len({j for _, j in three}) < 3:
            continue
        a = np.array([rows[i][1] for i, _ in three])
        b = np.array([marks[j][2] for _, j in three])
        slack = 3 * max(math.hypot(rows[i][2], marks[j][3]) for i, j in three)
        sides = [np.linalg.norm(p - p[[1, 2, 0]], axis=1) for p in (a, b)]
        if np.abs(sides[0] - sides[1]).max() > slack * 1.5:
            continue
        # Three things in one line leave the turn about that line open.
        if np.linalg.norm(np.cross(b[1] - b[0], b[2] - b[0])) < 0.15:
            continue
        turn = _kabsch(a, b)
        at = b.mean(0) - turn.T @ a.mean(0)
        start = Pose(at, turn, np.diag([0.3 ** 2] * 3 + [0.2 ** 2] * 3))
        if turn[1] @ [0, -1, 0] < 0.3 or not _possible(place, start):
            continue  # Upside down, or outside every room.
        pose, used = _near(start, rows, marks, loose=True)
        if len(used) < 3:
            continue
        rivals.append((len(used), pose.at))
        error = float(np.trace(pose.doubt[:3, :3]))
        if (len(used), -error) > (best[0], -best[1]):
            best = (len(used), error, pose, used)
    if best[2] is None:
        return None, [], "Too few known things are in the picture to tell where this is."
    if any(count >= best[0] and np.linalg.norm(at - best[2].at) > 0.5 for count, at in rivals):
        return None, [], "The things in the picture fit more than one position."
    if best[0] == 3 and len(rows) > 5:
        return None, [], "Too few of the things in the picture are where they were known."
    return best[2], best[3], ""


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
        self.lock = threading.Lock()

    def see(self, picture: np.ndarray | None = None, things: list[dict[str, Any]] | None = None,
            now: float | None = None) -> dict[str, Any]:
        """Find the camera from a picture (grey, or color as OpenCV reads it), from things that a
        detector found in it, or both."""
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
                self.odd = 0
                self.pose = _joined(self.pose, pose)
                return found(self.pose, "sheets", used, self.place)
            if things and self.memory is not None:
                when = time.time() if now is None else now
                pose, used, reason = from_things(self.memory, things, when, self.pose)
                if pose is not None:
                    self.pose = pose
                    return found(pose, "things", used, self.place)
                why = f"{why} {reason}"
            if self.pose is None:
                return lost(why)
            answer = found(self.pose, "steps", [], self.place)
            if answer["status"] == "lost":
                self.pose = None
            return answer

    def step(self, move: tuple[float, float, float] = (0, 0, 0),
             turn: tuple[float, float, float] = (0, 0, 0), sd_m: float = 0.02,
             sd_deg: float = 1.0) -> None:
        """The camera moved by `move` (metres right, down and ahead of itself), then turned by
        `turn` (degrees about its own right, down and forward axes), with these errors."""
        with self.lock:
            if self.pose is None:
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
            self.pose = None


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
