# SPDX-License-Identifier: Apache-2.0
"""What a camera could have seen: its field of view, the walls, open doors and things in the way.

Metres in the coordinates of the place: x to the right on the plan, z down the page, y up."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .place import Opening, Place, Room

ENDS_M = 0.05  # A wall or thing this close to the end of a line of sight does not block it.


@dataclass(frozen=True)
class Wall:
    one: tuple[float, float]
    two: tuple[float, float]
    low: float
    high: float
    # Openings that let sight through, as distances along the wall and heights.
    holes: tuple[tuple[float, float, float, float], ...] = ()


@dataclass(frozen=True)
class Block:
    """An upright box, turned about its vertical axis."""

    id: str
    middle: tuple[float, float, float]
    size: tuple[float, float, float]  # width, height, depth
    turn: float = 0.0


def opening_ids(place: Place) -> list[str]:
    """A name for each opening: its own, or its kind and number in the order of the file."""
    taken, names, count = {o.id for o in place.openings if o.id}, [], {}
    for opening in place.openings:
        if opening.id:
            names.append(opening.id)
            continue
        word = {"window": "window", "wide": "gap", "garage": "garage-door"}.get(
            opening.kind, "door")
        while True:
            count[word] = count.get(word, 0) + 1
            if (name := f"{word}-{count[word]}") not in taken:
                break
        names.append(name)
    return names


def on_wall(opening: Opening, one: tuple[float, float], two: tuple[float, float],
            level: int) -> tuple[float, float] | None:
    """Where an opening lies along a wall, or None when it is in another wall."""
    across, along = (0, 1) if opening.axis == "x" else (1, 0)
    if (opening.level != level or abs(one[across] - two[across]) > 0.02
            or abs(one[across] - opening.c) > 0.14):
        return None
    low, high = sorted((one[along], two[along]))
    a, b = max(low, opening.a), min(high, opening.b)
    if b - a < 0.05:
        return None
    ends = (a - one[along], b - one[along]) if two[along] > one[along] else (
        one[along] - b, one[along] - a)
    return ends


def edges(room: Room) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    corners = room.corners()
    return list(zip(corners, corners[1:] + corners[:1], strict=True))


def walls(place: Place, states: dict[str, str] | None = None) -> list[Wall]:
    """The walls of every room, with holes where a door stands open or there is glass."""
    states, names, out = states or {}, opening_ids(place), []
    for room in place.rooms:
        ground = place.ground(room.level)
        for one, two in edges(room):
            holes = []
            for name, opening in zip(names, place.openings, strict=True):
                clear = opening.kind in ("window", "patio") or (
                    states.get(name, opening.state) == "open")
                if clear and (span := on_wall(opening, one, two, room.level)):
                    holes.append((*span, ground + opening.y0, ground + opening.y1))
            out.append(Wall(one, two, ground, ground + place.ceiling_m, tuple(holes)))
    return out


@dataclass
class Eye:
    """A camera: where it is, how it is turned, and what it takes in."""

    at: np.ndarray
    turn: np.ndarray  # rows: right, down, forward of the camera in the place
    fov: tuple[float, float]  # radians, across and up
    near: float
    far: float
    sd_m: float = 0.0
    sd_rad: float = 0.0
    depth: np.ndarray | None = None
    walls: list[Wall] = field(default_factory=list)

    def inside(self, points: np.ndarray, sure: bool = True) -> np.ndarray:
        """Which points are in the picture. When sure, also if the camera's own position and
        direction are off by twice their stated error."""
        local = (points - self.at) @ self.turn.T
        ahead = local[:, 2]
        far = np.linalg.norm(local, axis=1)
        slack = 2 * self.sd_rad + np.arctan2(2 * self.sd_m, np.maximum(far, 0.05)) if sure else 0
        angles = np.abs(np.arctan2(local[:, :2], np.maximum(ahead, 1e-6)[:, None]))
        fits = (angles[:, 0] + slack < self.fov[0] / 2) & (angles[:, 1] + slack < self.fov[1] / 2)
        return fits & (ahead > self.near) & (far < self.far)

    def reaches(self, points: np.ndarray, blocks: list[Block]) -> np.ndarray:
        """Which points have nothing between them and the camera."""
        way = points - self.at
        far = np.maximum(np.linalg.norm(way, axis=1), 1e-6)
        end = 1 - ENDS_M / far
        free = np.ones(len(points), bool)
        for wall in self.walls:
            free &= ~_crosses(self.at, way, end, wall)
        for block in blocks:
            free &= ~_enters(self.at, way, end, block)
        if self.depth is not None:
            free = self._measured(points, far, free)
        return free

    def _measured(self, points: np.ndarray, far: np.ndarray, free: np.ndarray) -> np.ndarray:
        """Where the camera measured distance, that decides instead of the plan."""
        rows, columns = self.depth.shape
        local = (points - self.at) @ self.turn.T
        ahead = np.maximum(local[:, 2], 1e-6)
        half = np.tan(np.array(self.fov) / 2)
        u = ((local[:, 0] / ahead / half[0] + 1) / 2 * columns).astype(int)
        v = ((local[:, 1] / ahead / half[1] + 1) / 2 * rows).astype(int)
        ok = (u >= 0) & (u < columns) & (v >= 0) & (v < rows)
        read = np.full(len(points), np.nan)
        read[ok] = self.depth[v[ok], u[ok]]
        slack = 0.1 + 2 * self.sd_m + 0.03 * far
        return np.where(np.isnan(read), free, read > far - slack)


def _crosses(eye: np.ndarray, way: np.ndarray, end: np.ndarray, wall: Wall) -> np.ndarray:
    one, along = np.array(wall.one), np.array(wall.two) - np.array(wall.one)
    long = float(np.hypot(*along))
    if long < 1e-6:
        return np.zeros(len(way), bool)
    flat, start = way[:, [0, 2]], one - eye[[0, 2]]
    cross = flat[:, 0] * along[1] - flat[:, 1] * along[0]
    cross = np.where(np.abs(cross) < 1e-9, np.nan, cross)
    with np.errstate(invalid="ignore"):
        t = (start[0] * along[1] - start[1] * along[0]) / cross
        s = (start[0] * flat[:, 1] - start[1] * flat[:, 0]) / cross * long
        high = eye[1] + t * way[:, 1]
        hit = (t > 0) & (t < end) & (s >= -0.01) & (s <= long + 0.01) & (
            high > wall.low) & (high < wall.high)
        for a, b, low, top in wall.holes:
            hit &= ~((s > a) & (s < b) & (high > low) & (high < top))
    return np.nan_to_num(hit).astype(bool)


def into(block: Block, points: np.ndarray) -> np.ndarray:
    """Points in the block's own axes, from its middle."""
    c, s = np.cos(block.turn), np.sin(block.turn)
    off = points - np.array(block.middle)
    return np.stack([off[:, 0] * c - off[:, 2] * s, off[:, 1], off[:, 0] * s + off[:, 2] * c], 1)


def _enters(eye: np.ndarray, way: np.ndarray, end: np.ndarray, block: Block) -> np.ndarray:
    half = np.array(block.size) / 2
    start = into(block, eye[None])[0]
    if (np.abs(start) < half).all():
        return np.zeros(len(way), bool)  # The camera is inside, so the box is not that solid.
    local = into(Block(block.id, (0, 0, 0), block.size, block.turn), way)
    local = np.where(np.abs(local) < 1e-9, 1e-9, local)
    one, two = (-half - start) / local, (half - start) / local
    first = np.minimum(one, two).max(axis=1)
    last = np.maximum(one, two).min(axis=1)
    return (first < last) & (last > 0) & (first < end)


def samples(block: Block) -> np.ndarray:
    """Points on a thing that show whether it can be seen: its middle, top and sides."""
    half = np.array(block.size) / 2 * 0.8
    local = np.array([[0, 0, 0], [0, 1, 0], [1, 0, 0], [-1, 0, 0], [0, 0, 1], [0, 0, -1]]) * half
    c, s = np.cos(block.turn), np.sin(block.turn)
    turned = np.stack([local[:, 0] * c + local[:, 2] * s, local[:, 1],
                       -local[:, 0] * s + local[:, 2] * c], 1)
    return turned + np.array(block.middle)
