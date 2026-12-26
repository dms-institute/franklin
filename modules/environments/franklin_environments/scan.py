# SPDX-License-Identifier: Apache-2.0
"""Measure rooms from ordinary photos of printed sheets taped to the walls.

Every sheet carries a different code of known size, so a blank wall has something to look at, the
result has a true scale, and one plain camera is enough. Sheets and photos are solved together
(bundle adjustment). Room walls are then the planes the sheets hang on.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

SHEETS = 200  # Sheet numbers run from 1 to this.
FLOOR = 181  # From this number on, sheets lie on the floor. The others hang on walls.
SQUARE_M = 0.15  # The side of the black square when printed at full size.
PHOTOS, LONG = 400, 2000
HALF = 0.06  # Rooms meet at the middle of a wall this many metres thick on each side.
SHARED = 0.45  # Facing walls of two rooms closer than this are two sides of one wall.
OPENINGS = {"door", "window", "gap", "garage"}
_CODES = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)


@dataclass
class Photo:
    id: int
    room: str
    lens: str
    size: tuple[int, int]
    seen: dict[int, np.ndarray]
    jpeg: bytes
    tones: dict[int, tuple[float, ...]] = field(default_factory=dict)


@dataclass
class Solved:
    cameras: dict[int, tuple[np.ndarray, np.ndarray]]  # photo: world to camera
    sheets: dict[int, tuple[np.ndarray, np.ndarray]]  # sheet: sheet to world
    lenses: dict[str, np.ndarray]  # focal length over the long side, k1, k2
    error_px: float
    order: list[int] = field(default_factory=list)
    doubt: np.ndarray | None = None  # covariance of the sheets' positions, in this order

    def between(self, one: int, two: int) -> float:
        """The standard error in metres of the distance from one wall to the other, straight
        out from the first sheet."""
        a, b = (3 * self.order.index(s) for s in (one, two))
        pull = np.zeros(len(self.doubt))
        way = self.sheets[one][0][:, 2]
        pull[a:a + 3], pull[b:b + 3] = way, -way
        return float(np.sqrt(max(0.0, pull @ self.doubt @ pull)))


def sheet_svg(number: int) -> str:
    """The code of one sheet as an SVG of 10 by 10 cells, with the white edge readers need."""
    cells = cv2.aruco.generateImageMarker(_CODES, number, 8)
    dark = "".join(f"M{x + 1} {y + 1}h1v1h-1z" for y, x in np.argwhere(cells == 0))
    return (f'<svg viewBox="0 0 10 10" shape-rendering="crispEdges"><path fill="#fff" '
            f'd="M0 0h10v10H0z"/><path d="{dark}"/></svg>')


def corners_of(half: float) -> np.ndarray:
    return np.array([[-half, half, 0], [half, half, 0], [half, -half, 0], [-half, -half, 0]])


def detect(image: np.ndarray) -> tuple[dict[int, np.ndarray], list[int]]:
    """Every sheet in a grey picture, and the numbers that appear twice."""
    how = cv2.aruco.DetectorParameters()
    how.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    how.errorCorrectionRate = 0.3
    found, ids, _ = cv2.aruco.ArucoDetector(_CODES, how).detectMarkers(image)
    seen: dict[int, np.ndarray] = {}
    twice = []
    for corners, number in zip(found, [] if ids is None else ids.ravel(), strict=True):
        number, corners = int(number), corners.reshape(4, 2).astype(float)
        if not 1 <= number <= SHEETS or cv2.contourArea(corners.astype(np.float32)) < 14 ** 2:
            continue
        if number in seen:
            twice.append(number)
        seen[number] = corners
    for number in twice:
        seen.pop(number, None)
    return seen, twice


def wall_tone(image: np.ndarray, corners: np.ndarray) -> tuple[float, ...] | None:
    """The color of the wall around a sheet, judged against the white of the paper beside it."""
    square = np.array([[-1, 1], [1, 1], [1, -1], [-1, -1]], np.float32)
    to_image = cv2.getPerspectiveTransform(square, corners.astype(np.float32))

    def look(points: list[tuple[float, float]]) -> np.ndarray | None:
        at = cv2.perspectiveTransform(np.array([points], np.float32), to_image)[0]
        inside = [(int(x), int(y)) for x, y in at
                  if 0 <= x < image.shape[1] and 0 <= y < image.shape[0]]
        if len(inside) < 4:
            return None
        return np.median([(image[y, x] / 255.0) ** 2.2 for x, y in inside], axis=0)

    # The square is 2 units wide. A4 and Letter end 1.45 out at the sides and 1.86 or more up.
    steps = np.linspace(-0.9, 0.9, 7)
    paper = look([(side * 1.13, s) for side in (-1, 1) for s in steps])
    wall = look([(side * out, s) for side in (-1, 1) for out in (1.75, 1.95) for s in steps])
    if paper is None or wall is None or paper.min() < 0.05 or paper.max() > 0.98:
        return None
    return tuple(float(v) for v in np.clip(wall / paper * 0.88, 0.01, 0.95)[::-1])


def _skew(v: np.ndarray) -> np.ndarray:
    x, y, z, o = v[..., 0], v[..., 1], v[..., 2], np.zeros(v.shape[:-1])
    return np.stack([np.stack([o, -z, y], -1), np.stack([z, o, -x], -1),
                     np.stack([-y, x, o], -1)], -2)


def _turned(w: np.ndarray) -> np.ndarray:
    return cv2.Rodrigues(np.asarray(w, float))[0]


def _project(p: np.ndarray, lens: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    xy = p[..., :2] / p[..., 2:]
    r2 = (xy ** 2).sum(-1, keepdims=True)
    f = lens[0] * max(size)
    return f * xy * (1 + lens[1] * r2 + lens[2] * r2 ** 2) + np.array(size) / 2


def _flat(points: np.ndarray, lens: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Pixels to directions, with the bending of the lens taken out."""
    bent = (np.asarray(points, float) - np.array(size) / 2) / (lens[0] * max(size))
    xy = bent.copy()
    for _ in range(12):
        r2 = (xy ** 2).sum(-1, keepdims=True)
        xy = bent / (1 + lens[1] * r2 + lens[2] * r2 ** 2)
    return xy


def _angle(a: np.ndarray, b: np.ndarray) -> float:
    """Degrees between two turns."""
    return math.degrees(math.acos(max(-1.0, min(1.0, (float(np.vdot(a, b)) - 1) / 2))))


def _log(turn: np.ndarray) -> np.ndarray:
    return cv2.Rodrigues(turn)[0].ravel()


# How an upright sheet on each of four square walls is turned: a quarter turn about up each time.
QUARTERS = [np.round(_turned(np.array([0, k * np.pi / 2, 0]))) for k in range(4)]
_QUARTERS = np.array([q.ravel() for q in QUARTERS])
UP = np.array([0.0, 1, 0])
SURE = 12.0  # Cost by which a reading of a picture must beat the next to be used early.


def _onto_floor(turn: np.ndarray) -> np.ndarray:
    """The nearest turn that lays a sheet flat."""
    axis = np.cross(turn[:, 2], UP)
    size = np.linalg.norm(axis)
    if size < 1e-9:
        return turn
    return _turned(axis / size * np.arctan2(size, turn[:, 2] @ UP)) @ turn


def _hung(sheet: int, turn: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """How far a sheet is from hanging square, and how firmly each direction is believed."""
    if sheet >= FLOOR:
        return _log(turn @ _onto_floor(turn).T), 1 / np.radians([0.8, 1e4, 0.8])
    target = QUARTERS[int(np.argmax(_QUARTERS @ turn.ravel()))]
    # Walls stand straight (0.8 degrees), meet nearly square (1.2), and sheets hang crooked (4).
    firm = np.abs(target @ np.array([0.8, 0, 4.0])) + [0, 1.2, 0]
    return _log(turn @ target.T), 1 / np.radians(firm)


def _adjust(photos: dict[int, Photo], cameras: dict, sheets: dict, lenses: dict,
            box: np.ndarray, rounds: int, held: tuple = (),
            square: bool = True, told: Solved | None = None) -> tuple[float, float]:
    """Improve everything together (Levenberg and Marquardt, Huber loss). Held sheets, and the
    lenses with them, stay as they are. Unless all walls are known to be square, a few may be at
    odd angles. Returns the pixels off and the total cost."""
    cams, tags, glass = list(cameras), list(sheets), list(lenses)
    base_s, base_l = len(cams) * 6, (len(cams) + len(tags)) * 6
    total = base_l + len(glass) * 3
    pairs = [(i, tags.index(s), c, s) for i, c in enumerate(cams) for s in photos[c].seen
             if s in sheets]
    ci, si = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])
    li = np.array([glass.index(photos[p[2]].lens) for p in pairs])
    want = np.array([photos[p[2]].seen[p[3]] for p in pairs])
    long = np.array([max(photos[p[2]].size) for p in pairs], float)
    middle = np.array([photos[p[2]].size for p in pairs], float)[:, None] / 2
    slots = np.concatenate([ci[:, None] * 6 + np.arange(6), base_s + si[:, None] * 6 + np.arange(6),
                            base_l + li[:, None] * 3 + np.arange(3)], 1)
    prior, firm_l = np.array([0.76, 0.0, 0.0]), 1 / np.array([0.25, 0.15, 0.1])
    pinned = sheets[tags[0]][1].copy()
    still = np.zeros(total)
    for s in held:
        at = base_s + tags.index(s) * 6
        still[at:at + 6] = 1e12
    if held:
        still[base_l:] = 1e12

    def pack(poses: dict) -> tuple[np.ndarray, np.ndarray]:
        return np.array([r for r, _ in poses.values()]), np.array([t for _, t in poses.values()])

    def errors(rc, tc, rs, ts, lens):  # noqa: ANN001, ANN202
        local = np.einsum("nj,mij->mni", box, rs)[si]
        turned = np.einsum("mnj,mij->mni", local + ts[si][:, None], rc[ci])
        p = turned + tc[ci][:, None]
        z = np.maximum(p[..., 2:], 0.02)
        xy = p[..., :2] / z
        r2 = (xy ** 2).sum(-1, keepdims=True)
        k = lens[li][:, None]
        bend = 1 + k[..., 1:2] * r2 + k[..., 2:3] * r2 ** 2
        f = (lens[li, 0] * long)[:, None, None]
        return f * xy * bend + middle - want, local, turned, z, xy, r2, bend, f, k

    def cost(err, rs, ts, lens) -> float:  # noqa: ANN001
        far = np.linalg.norm(err, axis=-1)
        sum_ = np.where(far < 2, far ** 2, 4 * far - 4).sum()
        sum_ += (((lens - prior) * firm_l) ** 2).sum() + 1e6 * ((ts[0] - pinned) ** 2).sum()
        for s, r in zip(tags, rs, strict=True):
            off, firm = _hung(s, r)
            size = np.linalg.norm(off * firm)
            sum_ += size ** 2 if square or size < 3 else 6 * size - 9
        return float(sum_)

    (rc, tc), (rs, ts), lens = pack(cameras), pack(sheets), np.array([lenses[k] for k in glass])
    made, damp = errors(rc, tc, rs, ts, lens), 1e-3
    now = cost(made[0], rs, ts, lens)
    for _ in range(rounds):
        err, local, turned, z, xy, r2, bend, f, k = made
        d_xy = f[..., None] * (bend[..., None] * np.eye(2) + (2 * k[..., 1:2] + 4 * k[..., 2:3]
                               * r2)[..., None] * xy[..., :, None] * xy[..., None, :])
        d_p = np.zeros((*xy.shape[:2], 2, 3))
        d_p[..., 0, 0] = d_p[..., 1, 1] = 1 / z[..., 0]
        d_p[..., :, 2] = -xy / z
        d_p = d_xy @ d_p
        d_w = d_p @ rc[ci][:, None]
        jac = np.concatenate([
            d_p @ -_skew(turned), d_p, d_w @ -_skew(local), d_w,
            np.stack([xy * bend * long[:, None, None], f * xy * r2, f * xy * r2 ** 2], -1)], -1)
        weight = 1 / np.maximum(1, np.linalg.norm(err, axis=-1) / 2)
        scaled = jac * weight[..., None, None]
        a, b = np.zeros((total, total)), np.zeros(total)
        np.add.at(b, slots, -np.einsum("mnij,mni->mj", scaled, err))
        np.add.at(a, (slots[:, :, None], slots[:, None, :]),
                  np.einsum("mnij,mnik->mjk", scaled, jac))
        for n, (s, r) in enumerate(zip(tags, rs, strict=True)):
            off, firm = _hung(s, r)
            pull = firm ** 2 / (1 if square else max(1, np.linalg.norm(off * firm) / 3))
            at = base_s + n * 6 + np.arange(3)
            a[at, at] += pull
            b[at] -= pull * off
        at = base_s + np.arange(3, 6)
        a[at, at] += 1e6
        b[at] -= 1e6 * (ts[0] - pinned)
        for n in range(len(glass)):
            at = base_l + n * 3 + np.arange(3)
            a[at, at] += firm_l ** 2
            b[at] -= firm_l ** 2 * (lens[n] - prior)
        a[np.arange(total), np.arange(total)] += still
        better = False
        for _ in range(8):
            step = np.linalg.solve(a + np.diag(damp * np.diag(a) + 1e-9), b)
            sc, ss = step[:base_s].reshape(-1, 6), step[base_s:base_l].reshape(-1, 6)
            new = (np.array([_turned(w) for w in sc[:, :3]]) @ rc, tc + sc[:, 3:],
                   np.array([_turned(w) for w in ss[:, :3]]) @ rs, ts + ss[:, 3:],
                   np.clip(lens + step[base_l:].reshape(-1, 3), [0.3, -0.5, -0.5], [3, 0.5, 0.5]))
            tried = errors(*new)
            then = cost(tried[0], new[2], new[3], new[4])
            if then < now:
                better = now - then > 1e-6 * now
                (rc, tc, rs, ts, lens), made, now = new, tried, then
                damp = max(damp / 8, 1e-9)
                break
            damp *= 6
        if not better:
            break
    cameras.update(zip(cams, zip(rc, tc, strict=True), strict=True))
    sheets.update(zip(tags, zip(rs, ts, strict=True), strict=True))
    lenses.update(zip(glass, lens, strict=True))
    if told:
        # How far the answer could move without the pictures fitting any worse than they do.
        far = np.linalg.norm(made[0], axis=-1)
        free = max(1, far.size * 2 - len(cams) * 6 - len(tags) * 6)
        noise = np.minimum(far, 3 * np.median(far)) ** 2
        spread = np.linalg.pinv(a, hermitian=True) * max(0.01, noise.sum() / free)
        at = (base_s + np.arange(len(tags))[:, None] * 6 + np.arange(3, 6)).ravel()
        told.order, told.doubt = tags, spread[np.ix_(at, at)]
    return float(np.median(np.linalg.norm(made[0], axis=-1))), now


def _views(box: np.ndarray, corners: np.ndarray, lens: np.ndarray,
           size: tuple[int, int]) -> list[tuple[np.ndarray, np.ndarray, float]]:
    """How one sheet can stand before the camera: up to two ways, with the misfit in pixels."""
    many, turns, moves, _ = cv2.solvePnPGeneric(
        box, _flat(corners, lens, size), np.eye(3), None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
    out = []
    for i in range(many):
        r, t = _turned(turns[i]), moves[i].ravel()
        p = box @ r.T + t
        if (p[:, 2] > 0.02).all():
            off = _project(p, lens, size) - corners
            out.append((r, t, float(np.sqrt((off ** 2).sum(1).mean()))))
    return out


def _fit(sheet: int, turn: np.ndarray, views: list) -> tuple[float, int, int, float]:
    """How well a sheet agrees with a camera's turn: the score, which view, which wall, and how
    much worse the next choice is."""
    options = [(99.0, 0, 0)]
    for j, (r, _, off) in enumerate(views):
        if sheet >= FLOOR:
            tilt = np.degrees(np.arccos(np.clip((turn @ UP) @ r[:, 2], -1, 1)))
            options.append((off + tilt / 6, j, 0))
        else:
            options += [(off + _angle(turn @ q, r) / 6, j, k) for k, q in enumerate(QUARTERS)]
    options.sort()
    return *options[0], options[min(1, len(options) - 1)][0] - options[0][0]


def _same_walls(a: np.ndarray, b: np.ndarray) -> bool:
    """True for two camera turns that differ only by which wall is called which."""
    return min(_angle(a, b @ q) for q in QUARTERS) < 9


def _hold(photo: Photo, turn: np.ndarray, move: np.ndarray, views: dict, known: dict,
          lens: np.ndarray, box: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, dict]:
    """Settle one picture and all its sheets together. The cost says how well this reading of the
    picture agrees with sheets that hang square."""
    sheets = dict(known)
    for s, ways in views.items():
        if s not in sheets and ways:
            _, j, k, _ = _fit(s, turn, ways)
            sheets[s] = (QUARTERS[k] if s < FLOOR else _onto_floor(turn.T @ ways[j][0]),
                         turn.T @ (ways[j][1] - move))
    camera, lenses = {photo.id: (turn, move)}, {photo.lens: lens.copy()}
    cost = _adjust({photo.id: photo}, camera, sheets, lenses, box, 12, tuple(known))[1]
    return cost, *camera[photo.id], sheets


def _frames(photo: Photo, views: dict, lens: np.ndarray, box: np.ndarray) -> list:
    """The ways the camera can have been turned against the walls, from one picture, best first.
    Which wall is which stays open."""
    options = []
    for sheet, ways in views.items():
        for r, _, off in ways if sheet < FLOOR else ():
            score = off + sum(min(8, _fit(s, r, v)[0]) for s, v in views.items() if s != sheet)
            options.append((score, len(options), r))
    apart: list[np.ndarray] = []
    for _, _, r in sorted(options, key=lambda one: one[:2]):
        if not any(_same_walls(r, other) for other in apart):
            apart.append(r)
    # The first wall sheet leads, so that the walls keep their names while the picture settles.
    made = [_hold(photo, r, np.zeros(3), views, {}, lens, box)[:2] for r in apart[:4]]
    out: list[tuple[float, np.ndarray]] = []
    for cost, r in sorted(made, key=lambda one: one[0]):
        if not any(_same_walls(r, other) for _, other in out):
            out.append((cost, r))
    return out


def _chain(photos: dict[int, Photo], box: np.ndarray, focal: float, start: int) -> Solved | None:
    """Start at one picture and add pictures and sheets that connect to what is known."""
    lenses = {photo.lens: np.array([focal, 0.0, 0.0]) for photo in photos.values()}
    views = {c: {s: _views(box, at, lenses[p.lens], p.size) for s, at in p.seen.items()}
             for c, p in photos.items()}
    frames = {c: _frames(photos[c], v, lenses[photos[c].lens], box) for c, v in views.items()}
    area = {c: sum(cv2.contourArea(at.astype(np.float32)) for at in p.seen.values())
            for c, p in photos.items()}

    def margin(costs: list[float]) -> float:
        return min(costs[1] - costs[0], 40.0) if len(costs) > 1 else 40.0

    begins = sorted((c for c in photos if len(photos[c].seen) > 1 and frames[c]),
                    key=lambda c: (-margin([one[0] for one in frames[c]]), -area[c]))
    if start >= len(begins):
        return None
    begin = begins[start]
    sheets: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    cameras: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def place(c: int) -> tuple[float, tuple] | None:
        """Where a picture was taken from, after how clear that is."""
        photo, known = photos[c], [s for s in photos[c].seen if s in sheets]
        lens = lenses[photo.lens]
        world = np.concatenate([box @ sheets[s][0].T + sheets[s][1] for s in known])
        corners = np.concatenate([photo.seen[s] for s in known])
        flat = _flat(corners, lens, photo.size)
        starts = [r @ q for _, r in frames[c] for q in QUARTERS]
        starts += [r @ sheets[s][0].T for s in known for r, _, _ in views[c][s]]
        options = []
        for r in starts:
            near = min(known, key=lambda s: _nearest(r, sheets[s][0], views[c][s]))
            if not views[c][near]:
                continue
            tv = min(views[c][near], key=lambda v: _angle(v[0], r @ sheets[near][0]))[1]
            t = tv - r @ sheets[near][1]
            _, turn, move = cv2.solvePnP(world, flat, np.eye(3), None, _log(r).reshape(3, 1),
                                         t.reshape(3, 1).copy(), True)
            r, t = _turned(turn), move.ravel()
            p = world @ r.T + t
            if (p[:, 2] < 0.02).any():
                continue
            off = float(np.sqrt(((_project(p, lens, photo.size) - corners) ** 2).sum(1).mean()))
            # Sheets not known yet must also be able to hang on square walls.
            rest = [min(8, _fit(s, r, v)[0]) for s, v in views[c].items() if s not in sheets]
            options.append((off + sum(rest), len(options), r, t))
        apart: list[tuple] = []
        for _, _, r, t in sorted(options, key=lambda one: one[:2]):
            if not any(_angle(r, other[0]) < 5 for other in apart):
                apart.append((r, t))
        had = {s: sheets[s] for s in known}
        made = sorted((_hold(photo, r, t, views[c], had, lens, box) for r, t in apart[:3]),
                      key=lambda one: one[0])
        if not made:
            return None
        others = [one[0] for one in made[1:] if _angle(one[1], made[0][1]) > 5]
        return margin([made[0][0], *others[:1]]), made[0][1:]

    def _nearest(r: np.ndarray, sheet: np.ndarray, ways: list) -> float:
        return min((_angle(v, r @ sheet) for v, _, _ in ways), default=np.inf)

    def join(c: int, r: np.ndarray, t: np.ndarray, found: dict, sure: float) -> None:
        cameras[c] = (r, t)
        left.discard(c)
        for s, ways in views[c].items():
            if s not in sheets and ways and s in found and _fit(s, r, ways)[3] >= sure:
                sheets[s] = found[s]

    left, last, sure = set(photos), 1, SURE
    join(begin, *_hold(photos[begin], frames[begin][0][1], np.zeros(3), views[begin], {},
                       lenses[photos[begin].lens], box)[1:], 0.0)
    tried: dict[int, tuple[frozenset, Any]] = {}
    while left:
        ready = []
        for c in left:
            known = frozenset(s for s in photos[c].seen if s in sheets)
            if known and tried.get(c, (None,))[0] != known:
                tried[c] = (known, place(c))
            if known and tried[c][1] is not None:
                ready.append((tried[c][1][0], len(known), area[c], c))
        # Pictures that can be read two ways wait until better ones have been used.
        if not ready or max(ready)[0] < sure:
            if sure == 0:
                break
            sure = 0 if sure < 1 else sure / 2
            continue
        c = max(ready)[3]
        join(c, *tried[c][1][1], sure / 10)
        if len(cameras) - last >= max(2, last // 4):
            last = len(cameras)
            _adjust(photos, cameras, sheets, lenses, box, 15)
            tried.clear()
    # Pictures of sheets that were left out as unclear can add them now.
    for c, (r, t) in list(cameras.items()):
        if any(s not in sheets for s in photos[c].seen):
            had = {s: sheets[s] for s in photos[c].seen if s in sheets}
            join(c, r, t, _hold(photos[c], r, t, views[c], had, lenses[photos[c].lens], box)[3],
                 0.0)
    error, _ = _adjust(photos, cameras, sheets, lenses, box, 60)
    return Solved(cameras, sheets, lenses, error)


def _misfit(photos: dict[int, Photo], made: Solved, box: np.ndarray) -> dict[int, float]:
    """How many pixels each picture is off."""
    out = {}
    for c, (r, t) in made.cameras.items():
        photo = photos[c]
        out[c] = float(np.mean([np.linalg.norm(_project(
            (box @ made.sheets[s][0].T + made.sheets[s][1]) @ r.T + t,
            made.lenses[photo.lens], photo.size) - at, axis=1)
            for s, at in photo.seen.items() if s in made.sheets]))
    return out


def solve(photos: list[Photo], square_m: float) -> Solved | None:
    usable = {photo.id: photo for photo in photos if photo.seen}
    box, best, least = corners_of(square_m / 2), None, np.inf
    # A wrong start shows itself in pictures that do not fit, and another is then tried.
    for start, focal in ((0, 0.76), (1, 0.76), (0, 0.95), (2, 0.76), (0, 0.6), (3, 0.85)):
        made = _chain(usable, box, focal, start)
        if made is None:
            continue
        off = _misfit(usable, made, box)
        poor = sum(off.get(c, np.inf) > 3 for c in usable) / len(usable) + made.error_px / 100
        if poor < least:
            best, least = made, poor
        if least < 0.1:
            break
    if best is None:
        return None
    # A photo that still does not fit was zoomed, blurred or saw a sheet that has moved.
    for c, off in _misfit(usable, best, box).items():
        if off > max(5, 6 * best.error_px) and len(best.cameras) > 2:
            del best.cameras[c]
    held = {s for c in best.cameras for s in usable[c].seen}
    best.sheets = {s: pose for s, pose in best.sheets.items() if s in held}
    best.error_px, _ = _adjust(usable, best.cameras, best.sheets, best.lenses, box, 40,
                               square=False, told=best)
    return best


def _level(solved: Solved) -> np.ndarray:
    """The last small turn that puts y up and the walls along x and z, from wall planes alone."""
    walls = np.array([r[:, 2] for s, (r, _) in solved.sheets.items() if s < FLOOR])
    pull = walls.T @ walls
    for s, (r, _) in solved.sheets.items():
        if s >= FLOOR:
            pull += np.eye(3) - np.outer(r[:, 2], r[:, 2])
    pull += 0.02 * (np.eye(3) - np.outer(UP, UP))
    up = np.linalg.eigh(pull)[1][:, 0]
    up = up if up @ UP > 0 else -up
    side = np.cross(up, [0, 0, 1.0])
    side /= np.linalg.norm(side)
    turn = np.stack([side, up, np.cross(side, up)])
    flat = walls @ turn.T
    angle = np.arctan2(flat[:, 2], flat[:, 0])
    yaw = np.arctan2(np.sin(4 * angle).sum(), np.cos(4 * angle).sum()) / 4
    c, s = np.cos(yaw), np.sin(yaw)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ turn


SIDES = {(0, 1): "x0", (0, -1): "x1", (2, 1): "z0", (2, -1): "z1"}
ACROSS = {"x0": "x1", "x1": "x0", "z0": "z1", "z1": "z0"}


_TURN = threading.Semaphore(1)  # One place is worked out at a time. The others wait.
AUTO = "auto"  # Given as the room of a picture when its sheets shall tell the room.
SET = 6  # Wall sheets that are printed for one room. Each room also has one floor sheet.


def group(sheet: int) -> int:
    """The number of the room a sheet was printed for, from 1."""
    return sheet - FLOOR + 1 if sheet >= FLOOR else (sheet - 1) // SET + 1


def _share(at: np.ndarray) -> float:
    return cv2.contourArea(at.astype(np.float32))


class Scan:
    """One scan in progress. It is held in memory only."""

    def __init__(self, photos: int = PHOTOS) -> None:
        self.lock, self.most = threading.RLock(), photos
        self.clear()

    def clear(self) -> None:
        with self.lock:
            self.name, self.rooms, self.square_m = "Scanned place", [], SQUARE_M
            self.ceiling_m: float | None = None
            self.photos: dict[int, Photo] = {}
            self.auto = False
            self.marks: list[dict[str, Any]] = []
            self.next = 1
            self.solved: Solved | None = None
            self.version = getattr(self, "version", 0) + 1
            self.working, self.answer = False, None

    def set(self, asked: dict[str, Any]) -> None:
        with self.lock:
            rooms = asked.get("rooms", self.rooms)
            if not isinstance(rooms, list) or len(rooms) > 40 or not all(
                    isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]
                    and isinstance(r.get("name"), str) and r["name"].strip() for r in rooms):
                raise ValueError("Every room needs a name.")
            if len({r["id"] for r in rooms}) != len(rooms):
                raise ValueError("Two rooms have the same id.")
            square, high = asked.get("square_mm"), asked.get("ceiling_m", self.ceiling_m)
            if square is not None and not (_number(square) and 40 <= square <= 1000):
                raise ValueError("Give the side of the black square in millimetres, 40 to 1000.")
            if high is not None and not (_number(high) and 1.8 <= high <= 6):
                raise ValueError("Give the ceiling height in metres, 1.8 to 6.")
            name = asked.get("name", self.name)
            if not isinstance(name, str):
                raise ValueError("The name must be text.")
            self.rooms = [{"id": r["id"], "name": r["name"].strip()[:80],
                           "use": str(r.get("use") or "plain")} for r in rooms]
            self.ceiling_m = high
            self.name = name.strip()[:80] or self.name
            if square is not None:
                self.square_m = square / 1000
            kept = {r["id"] for r in self.rooms}
            self.photos = {k: p for k, p in self.photos.items() if p.room in kept}
            self.marks = [m for m in self.marks if m["photo"] in self.photos]
            self._changed()

    def add(self, jpeg: bytes, room: str, lens: str, live: bool = False) -> dict[str, Any]:
        auto = room == AUTO
        if not auto and room not in {r["id"] for r in self.rooms}:
            raise ValueError("Choose a room first.")
        # The size is read before the picture is opened, so that a small file cannot fill memory.
        if not jpeg.startswith(b"\xff\xd8") or not _fits(jpeg):
            raise ValueError(f"Send a JPEG of up to {LONG} pixels.")
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("This picture could not be read.")
        size = (image.shape[1], image.shape[0])
        seen, twice = detect(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
        # A phone turned on its side has the same lens.
        lens = f"{lens[:20]}:{max(size)}x{min(size)}"
        answer = {"size": size, "kept": False, "twice": twice,
                  "sheets": [{"id": k, "corners": (v / size).tolist()} for k, v in seen.items()]}
        with self.lock:
            if auto:
                if self.photos and not self.auto:
                    raise ValueError("The rooms of this scan were chosen by hand. Go on there, or "
                                     "clear it to record a new one.")
                if not seen:
                    return answer | {"state": self.state()}
                room = self._told(seen)
            if live and (not seen or self._stale(seen, room, lens, max(size))):
                return answer | {"state": self.state()}
            if len(self.photos) >= self.most:
                raise ValueError(f"A scan holds {self.most} pictures. Remove some first.")
            if auto:
                self._open(seen)
            tones = {k: tone for k, v in seen.items() if (tone := wall_tone(image, v))}
            photo = Photo(self.next, room, lens, size, seen, jpeg, tones)
            self.photos[photo.id] = photo
            self.next += 1
            self._changed()
            return answer | {"kept": True, "photo": photo.id, "state": self.state()}

    def _told(self, seen: dict[int, np.ndarray]) -> str:
        """The room whose sheets fill most of a picture."""
        size: dict[int, float] = {}
        for sheet, at in seen.items():
            size[group(sheet)] = size.get(group(sheet), 0) + _share(at)
        return f"room-{max(size, key=lambda n: size[n])}"

    def _open(self, seen: dict[int, np.ndarray]) -> None:
        """Add the rooms whose sheets are seen for the first time."""
        if not self.auto:
            self.auto, self.rooms = True, []
        have = {room["id"] for room in self.rooms}
        for n in sorted({group(sheet) for sheet in seen}):
            if f"room-{n}" not in have:
                self.rooms.append({"id": f"room-{n}", "name": f"Room {n}", "use": "plain"})
        self.rooms.sort(key=lambda room: int(room["id"][5:]) if room["id"][5:].isdigit() else 999)

    def _stale(self, seen: dict[int, np.ndarray], room: str, lens: str, long: int) -> bool:
        """True when a kept picture already shows these sheets from nearly the same place."""
        for photo in list(self.photos.values())[-40:]:
            if photo.room == room and photo.lens == lens and set(seen) <= set(photo.seen) and max(
                    np.abs(seen[s] - photo.seen[s]).max() for s in seen) < 0.05 * long:
                return True
        return False

    def remove(self, photo: int) -> None:
        with self.lock:
            self.photos.pop(photo, None)
            self.marks = [m for m in self.marks if m["photo"] != photo]
            self._changed()

    def mark(self, marks: Any) -> None:
        if not isinstance(marks, list) or len(marks) > 1000:
            raise ValueError("Send a list of marks.")
        clean = []
        for one in marks:
            points = one.get("points") if isinstance(one, dict) else None
            kind = one.get("kind") if points else None
            need = 2 if kind in OPENINGS else 1
            if kind not in OPENINGS | {"ceiling", "part"} or one.get("photo") not in self.photos \
                    or not isinstance(points, list) or len(points) != need or not all(
                        isinstance(p, list) and len(p) == 2 and all(
                            _number(v) and 0 <= v <= 1 for v in p) for p in points):
                raise ValueError("A mark could not be read.")
            row = {"photo": one["photo"], "kind": kind, "points": points}
            if kind == "part":
                row |= {"part": str(one.get("part")), "name": str(one.get("name") or "")[:80]}
            clean.append(row)
        with self.lock:
            self.marks = clean
            self.answer = None

    def state(self) -> dict[str, Any]:
        with self.lock:
            return self._state()

    def _state(self) -> dict[str, Any]:
        owner = self._owners()
        return {
            "name": self.name, "square_mm": self.square_m * 1000, "ceiling_m": self.ceiling_m,
            "rooms": [room | {"photos": sum(p.room == room["id"] for p in self.photos.values()),
                              "sheets": sorted(s for s, r in owner.items() if r == room["id"])}
                      for room in self.rooms],
            "photos": [{"id": p.id, "room": p.room, "size": p.size, "sheets": sorted(p.seen)}
                       for p in self.photos.values()],
            "marks": self.marks, "auto": self.auto, "working": self.working,
            "answered": self.answer is not None,
        }

    def _owners(self) -> dict[int, str]:
        """The room of each sheet: the one it was printed for when the sheets tell the rooms, and
        otherwise the one whose pictures show it largest."""
        size: dict[int, dict[str, float]] = {}
        for photo in self.photos.values():
            for sheet, at in photo.seen.items():
                share = _share(at) / max(photo.size) ** 2
                rooms = size.setdefault(sheet, {})
                rooms[photo.room] = max(rooms.get(photo.room, 0), share)
        owner = {sheet: max(rooms, key=lambda r: rooms[r]) for sheet, rooms in size.items()}
        if self.auto:
            have = {room["id"] for room in self.rooms}
            owner |= {s: f"room-{group(s)}" for s in owner if f"room-{group(s)}" in have}
        return owner

    def _changed(self) -> None:
        self.version += 1
        self.solved = self.answer = None

    def start(self) -> None:
        """Work out the place beside the server, so that a phone may sleep meanwhile."""
        with self.lock:
            if self.working:
                return
            self.working, self.answer = True, None
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self) -> None:
        try:
            with _TURN:
                answer = self.build()
        except Exception as error:  # noqa: BLE001 - the page must hear of any failure
            answer = {"place": None, "notes": [f"This could not be worked out: {error}"]}
        with self.lock:
            self.working, self.answer = False, answer

    def build(self) -> dict[str, Any]:
        """Work out the place. Says what is missing in words when it cannot."""
        with self.lock:
            photos, square, version, solved = (
                list(self.photos.values()), self.square_m, self.version, self.solved)
        # Pictures may still arrive during the long part.
        solved = solved or solve(photos, square)
        with self.lock:
            if version != self.version:
                return {"place": None, "notes": ["The scan changed meanwhile. Work it out again."]}
            self.solved = solved
            return self._build()

    def _build(self) -> dict[str, Any]:
        notes: list[str] = []
        solved = self.solved
        if solved is None:
            return {"place": None, "notes": [
                "No picture shows two sheets at once. Step back so that sheets on two walls "
                "are in the same picture."]}
        lost = sorted({s for p in self.photos.values() for s in p.seen} - set(solved.sheets))
        if lost:
            notes.append(f"{_list(lost)} could not be connected to the rest. Take a picture that "
                         "shows one of them together with another sheet.")
        turn = _level(solved)
        where = {s: (turn @ r, turn @ t) for s, (r, t) in solved.sheets.items()}
        eyes = {c: (turn @ r.T, turn @ (-r.T @ t)) for c, (r, t) in solved.cameras.items()}
        floors = [float(t[1]) for s, (_, t) in where.items() if s >= FLOOR]
        ground = float(np.median(floors)) if floors else None
        if ground is None:
            notes.append(f"Lay a floor sheet (number {FLOOR} or higher) flat on the floor and take "
                         "a picture of it together with a sheet on a wall.")
        walls, skew = self._walls(where, notes)
        rooms = self._rooms(walls, notes)
        if not rooms or ground is None:
            return {"place": None, "notes": notes}
        inner = {k: dict(v) for k, v in rooms.items()}
        _join(rooms)
        high = self.ceiling_m
        tops = [hit[1] - ground for m in self.marks if m["kind"] == "ceiling"
                and (hit := self._hit(m, 0, eyes, inner, ground, 9)[0]) is not None]
        if high is None and tops:
            high = float(np.median(tops))
        if high is None or not 1.8 <= high <= 6:
            notes.append("The ceiling height is not known, so 2.4 m is used. Enter it, or tap "
                         "where a wall meets the ceiling in a picture.")
            high = 2.4
        openings, parts = self._marked(eyes, inner, rooms, ground, high, notes)
        left = min(r["x0"] for r in rooms.values())
        top = min(r["z0"] for r in rooms.values())
        paint, doubt = self._paint(walls), self._doubt(walls, inner)
        for room in self.rooms:
            for way, (near, far) in enumerate((("x0", "x1"), ("z0", "z1"))):
                if doubt.get(room["id"], [0, 0])[way] > 0.06:
                    one, two = (walls[room["id"]][side][0][1] for side in (near, far))
                    notes.append(f"{room['name']}: the distance between sheets {one} and {two} is "
                                 f"only known to {doubt[room['id']][way] * 100:.0f} cm. Take more "
                                 "pictures from the side, each with sheets on two walls.")
        made = {
            "schema": "franklin.environments.place.v1", "name": self.name,
            "source": f"Measured from {len(solved.cameras)} pictures of {len(solved.sheets)} "
                      f"printed sheets with a {self.square_m * 1000:.0f} mm square. Rooms are "
                      "taken as rectangles. Doors, windows and parts are where someone tapped.",
            "ceiling_m": round(high, 3),
            "rooms": [{"id": r["id"], "name": r["name"], "use": r["use"], "scanned": True,
                       "box": [round(v, 3) for v in (
                           rooms[r["id"]]["x0"] - left, rooms[r["id"]]["z0"] - top,
                           rooms[r["id"]]["x1"] - rooms[r["id"]]["x0"],
                           rooms[r["id"]]["z1"] - rooms[r["id"]]["z0"])],
                       **({"paint": paint[r["id"]]} if r["id"] in paint else {})}
                      for r in self.rooms if r["id"] in rooms],
            "openings": [o | {"c": round(o["c"] - (left if o["axis"] == "x" else top), 3),
                              "a": round(o["a"] - (top if o["axis"] == "x" else left), 3),
                              "b": round(o["b"] - (top if o["axis"] == "x" else left), 3)}
                         for o in openings],
            "parts": parts,
            "sheets": [{"id": s, "square_m": self.square_m,
                        "position": [round(float(v), 4) for v in t - (left, ground, top)],
                        "rotation": _quaternion(r),
                        "sd_m": round(solved.between(min(where), s), 4)}
                       for s, (r, t) in sorted(where.items())],
        }
        return {"place": made, "notes": notes, "error_px": round(solved.error_px, 2),
                "skew_deg": round(skew, 1), "doubt": doubt,
                "inside": {
                    k: [round(v["x1"] - v["x0"], 3), round(v["z1"] - v["z0"], 3)]
                    for k, v in inner.items()}}

    def _walls(self, where: dict, notes: list[str]) -> tuple[dict, float]:
        owner, walls, off = self._owners(), {}, []
        for sheet, (r, t) in where.items():
            n = r[:, 2]
            if sheet >= FLOOR:
                continue
            axis = 0 if abs(n[0]) > abs(n[2]) else 2
            angle = float(np.degrees(np.arccos(min(1.0, abs(n[axis])))))
            if angle > 15:
                notes.append(f"Sheet {sheet} is not square to the other walls, so it is left out.")
                continue
            off.append(angle)
            side = SIDES[axis, 1 if n[axis] > 0 else -1]
            walls.setdefault(owner[sheet], {}).setdefault(side, []).append((float(t[axis]), sheet))
        return walls, max(off, default=0.0)

    def _doubt(self, walls: dict, inner: dict) -> dict[str, list[float]]:
        """Twice the standard error of each room's width and depth, in metres."""
        return {room: [round(2 * self.solved.between(
            min(walls[room][low])[1], max(walls[room][high])[1]), 3)
            for low, high in (("x0", "x1"), ("z0", "z1"))] for room in inner}

    def _rooms(self, walls: dict, notes: list[str]) -> dict[str, dict[str, float]]:
        rooms = {}
        for room in self.rooms:
            found = walls.get(room["id"], {})
            if not found:
                notes.append(f"{room['name']} has no sheet on a wall yet.")
                continue
            for side in ACROSS:
                if side in found:
                    continue
                facing = found.get(ACROSS[side])
                notes.append(f"{room['name']} needs a sheet on the wall " + (
                    f"facing sheet {facing[0][1]}." if facing else
                    f"beside sheet {next(iter(found.values()))[0][1]}, on both sides."))
            if len(found) < 4:
                continue
            box = {}
            for side, rows in found.items():
                spots = [at for at, _ in rows]
                box[side] = float(np.mean(spots))
                if max(spots) - min(spots) > 0.12:
                    box[side] = min(spots) if side.endswith("0") else max(spots)
                    notes.append(f"{room['name']}: {_list(sorted(s for _, s in rows))} hang on "
                                 "walls at different depths. The room is drawn to the farthest.")
            if box["x1"] - box["x0"] < 0.4 or box["z1"] - box["z0"] < 0.4:
                notes.append(f"{room['name']} came out too small. Check which room its pictures "
                             "were taken in.")
                continue
            rooms[room["id"]] = box
        return rooms

    def _ray(self, photo: Photo, point: list[float], eyes: dict) -> tuple[np.ndarray, np.ndarray]:
        turn, eye = eyes[photo.id]
        xy = _flat(np.array(point) * photo.size, self.solved.lenses[photo.lens], photo.size)
        way = turn @ np.array([*xy, 1.0])
        return eye, way / np.linalg.norm(way)

    def views(self) -> list[tuple[bytes, tuple[int, int], np.ndarray, np.ndarray, np.ndarray]]:
        """Every picture with its size, its lens, where its camera was and how it was turned, in
        the coordinates of the place that was worked out. Rows: right, down, forward."""
        with self.lock:
            solved, answer = self.solved, self.answer
            if not solved or not answer or not answer.get("place"):
                return []
            turn, spot = _level(solved), {s["id"]: s for s in answer["place"]["sheets"]}
            first = next(iter(spot))
            move = np.array(spot[first]["position"]) - turn @ solved.sheets[first][1]
            return [(self.photos[c].jpeg, self.photos[c].size, solved.lenses[self.photos[c].lens],
                     turn @ (-r.T @ t) + move, (turn @ r.T).T)
                    for c, (r, t) in sorted(solved.cameras.items()) if c in self.photos]

    def _hit(self, mark: dict, index: int, eyes: dict, inner: dict, ground: float, high: float,
             walls_only: bool = True) -> tuple[np.ndarray | None, str, str]:
        """Where the line through a tapped point leaves the room the camera stood in."""
        photo = self.photos[mark["photo"]]
        if photo.id not in eyes:
            return None, "", ""
        eye, way = self._ray(photo, mark["points"][index], eyes)
        stood = [k for k, r in inner.items()
                 if r["x0"] - 0.1 < eye[0] < r["x1"] + 0.1
                 and r["z0"] - 0.1 < eye[2] < r["z1"] + 0.1]
        room = photo.room if photo.room in stood or not stood else stood[0]
        if room not in inner or not stood:
            return None, room, ""
        box, best = inner[room], (np.inf, "")
        planes = [("x0", 0, box["x0"]), ("x1", 0, box["x1"]),
                  ("z0", 2, box["z0"]), ("z1", 2, box["z1"])]
        if not walls_only:
            planes += [("floor", 1, ground), ("ceiling", 1, ground + high)]
        for name, axis, at in planes:
            toward = way[axis] < 0 if name.endswith("0") or name == "floor" else way[axis] > 0
            if toward and abs(way[axis]) > 1e-6:
                best = min(best, (max(0.0, (at - eye[axis]) / way[axis]), name))
        if not best[1]:
            return None, room, ""
        return eye + way * best[0], room, best[1]

    def _marked(self, eyes: dict, inner: dict, rooms: dict, ground: float, high: float,
                notes: list[str]) -> tuple[list, list]:
        names = {r["id"]: r["name"] for r in self.rooms}
        openings: list[dict[str, Any]] = []
        parts: list[dict[str, Any]] = []
        lost = 0
        for mark in self.marks:
            if mark["kind"] == "part":
                hit, room, _ = self._hit(mark, 0, eyes, inner, ground, high, False)
                if hit is None:
                    lost += 1
                    continue
                box = rooms[room]
                at = [100 * (hit[i] - box[lo]) / (box[hi] - box[lo])
                      for i, lo, hi in ((0, "x0", "x1"), (2, "z0", "z1"))]
                number = sum(p["kind"] == mark["part"] for p in parts) + 1
                name = mark["name"] or f"{names[room]} {mark['part']}"
                parts.append({"id": f"{mark['part']}-{number}", "name": name[:80],
                              "kind": mark["part"], "room": room,
                              "at": [round(float(np.clip(v, 0, 100)), 1) for v in at],
                              "detail": f"{hit[1] - ground:.2f} m above the floor, from a picture"})
            elif mark["kind"] in OPENINGS:
                (one, room, wall), (two, _, other) = (
                    self._hit(mark, i, eyes, inner, ground, high) for i in (0, 1))
                if one is None or two is None:
                    lost += 1
                    continue
                if wall != other:
                    notes.append(f"A {mark['kind']} in {names[room]} was tapped across two walls, "
                                 "so it is left out. Tap two opposite corners of it.")
                    continue
                opening = _opening(mark["kind"], one, two, wall, room, rooms, ground, high)
                if opening and not any(_same(opening, o) for o in openings):
                    openings.append(opening)
        if lost:
            notes.append(f"{lost} marked {'thing is' if lost == 1 else 'things are'} in a picture "
                         "that could not be placed.")
        return openings, parts

    def _paint(self, walls: dict) -> dict[str, str]:
        out = {}
        for room, sides in walls.items():
            sheets = {s for rows in sides.values() for _, s in rows}
            tones = [p.tones[s] for p in self.photos.values() for s in p.tones if s in sheets]
            if tones:
                tone = np.median(np.array(tones), axis=0) ** (1 / 2.2) * 255
                out[room] = "#" + "".join(f"{round(float(v)):02x}" for v in tone)
        return out


def _quaternion(turn: np.ndarray) -> list[float]:
    """A turn as w, x, y, z."""
    way = cv2.Rodrigues(turn)[0].ravel()
    angle = float(np.linalg.norm(way))
    axis = way / angle if angle > 1e-9 else np.zeros(3)
    return [round(float(v), 6) for v in (np.cos(angle / 2), *(axis * np.sin(angle / 2)))]


def _join(rooms: dict[str, dict[str, float]]) -> None:
    """Move measured wall faces to the middle of the wall, shared by the rooms on both sides."""
    faces = {k: dict(v) for k, v in rooms.items()}
    for box in rooms.values():
        for side in box:
            box[side] += -HALF if side.endswith("0") else HALF
    for a, first in faces.items():
        for b, second in faces.items():
            for axis, along in (("x", "z"), ("z", "x")):
                lap = min(first[along + "1"], second[along + "1"]) - max(
                    first[along + "0"], second[along + "0"])
                gap = second[axis + "0"] - first[axis + "1"]
                if a != b and lap > 0.2 and -0.1 < gap < SHARED:
                    middle = (second[axis + "0"] + first[axis + "1"]) / 2
                    rooms[a][axis + "1"] = rooms[b][axis + "0"] = middle
    # Outer walls of neighbours that are level within the measuring error are one straight wall.
    for a, first in rooms.items():
        for b, second in rooms.items():
            for axis, along in (("x", "z"), ("z", "x")):
                if a < b and min(abs(first[along + "0"] - second[along + "1"]),
                                 abs(first[along + "1"] - second[along + "0"])) < 0.01:
                    for side in (axis + "0", axis + "1"):
                        if 0 < abs(first[side] - second[side]) < 0.05:
                            first[side] = second[side] = (first[side] + second[side]) / 2


def _opening(kind: str, one: np.ndarray, two: np.ndarray, wall: str, room: str, rooms: dict,
             ground: float, high: float) -> dict[str, Any] | None:
    axis, along = ("x", 2) if wall[0] == "x" else ("z", 0)
    c = rooms[room][wall]
    a, b = sorted((float(one[along]), float(two[along])))
    y0, y1 = sorted(float(np.clip(p[1] - ground, 0, high)) for p in (one, two))
    if kind != "window" and y0 < 0.4:
        y0 = 0.0
    if b - a < 0.2 or y1 - y0 < 0.2:
        return None
    other = "z" if axis == "x" else "x"
    inside = any(k != room and abs(r[axis + ("0" if wall[1] == "1" else "1")] - c) < 0.02
                 and r[other + "0"] < (a + b) / 2 < r[other + "1"] for k, r in rooms.items())
    named = {"window": "window", "gap": "wide", "garage": "garage",
             "door": "need" if inside else "back"}[kind]
    return {"axis": axis, "c": c, "a": a, "b": b, "y0": round(y0, 3), "y1": round(y1, 3),
            "kind": named, "state": "open" if kind == "gap" else "closed",
            **({"hinge": "a", "into": -1 if wall[1] == "1" else 1} if kind == "door" else {})}


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    lap = min(a["b"], b["b"]) - max(a["a"], b["a"])
    return (a["axis"] == b["axis"] and abs(a["c"] - b["c"]) < 0.05
            and lap > 0.5 * min(a["b"] - a["a"], b["b"] - b["a"]))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def _list(sheets: list[int]) -> str:
    if len(sheets) == 1:
        return f"Sheet {sheets[0]}"
    return f"Sheets {', '.join(map(str, sheets[:-1]))} and {sheets[-1]}"


def _fits(jpeg: bytes) -> bool:
    """Read the size from a JPEG's frame header."""
    at = 2
    while at + 9 < len(jpeg) and jpeg[at] == 0xFF:
        kind = jpeg[at + 1]
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            high = int.from_bytes(jpeg[at + 5:at + 7], "big")
            wide = int.from_bytes(jpeg[at + 7:at + 9], "big")
            return 0 < high <= LONG and 0 < wide <= LONG
        at += 2 + int.from_bytes(jpeg[at + 2:at + 4], "big")
    return False
