# SPDX-License-Identifier: Apache-2.0
"""Where a robot can drive: free floor, doors, things in the way, and a route for its width.

The floor is cut into square cells. Walls, furniture and loose things come from the place and the
memory. A door that nobody measured is said to be unknown; none is made up."""

from __future__ import annotations

import math
import time as clock
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from .memory import Memory
from .place import Opening, Room
from .sight import Block, edges, into, on_wall, opening_ids

CELL_M = 0.05
WALL_M = 0.06  # Half of the thickness that a wall is taken to have.
DOOR_M = 0.16  # How far a doorway reaches to each side of the wall's line.
UNSIZED_M = 0.3  # A thing of unknown size is taken to be this wide, and said to be unsized.
MOST_CELLS = 4_000_000


@dataclass
class Floor:
    """One level as cells: `mask` is floor, `solid` is what cannot be moved, and `by` says which
    door or thing takes a cell (0 for none, else a place in `names`, from 1)."""

    level: int
    ground: float
    corner: tuple[float, float]
    mask: np.ndarray
    solid: np.ndarray
    by: list[tuple[str, np.ndarray]] = field(default_factory=list)

    def middle(self, row: Any, column: Any) -> tuple[Any, Any]:
        return (self.corner[0] + (column + 0.5) * CELL_M, self.corner[1] + (row + 0.5) * CELL_M)

    def cell(self, x: float, z: float) -> tuple[int, int]:
        rows, columns = self.mask.shape
        return (min(rows - 1, max(0, int((z - self.corner[1]) / CELL_M))),
                min(columns - 1, max(0, int((x - self.corner[0]) / CELL_M))))

    def clear(self, skip: bool = False) -> np.ndarray:
        """Metres from the middle of each cell to the nearest obstacle. With `skip`, doors and
        loose things are left out."""
        free = self.mask & ~self.solid
        if not skip:
            for _, cells in self.by:
                free &= ~cells
        return np.maximum(0.0, distance_transform_edt(np.pad(free, 1))[1:-1, 1:-1] - 0.5) * CELL_M


class Space:
    """The floor of a place as the memory knows it at one time."""

    def __init__(self, memory: Memory, height_m: float = 1.2, step_m: float = 0.02,
                 now: float | None = None) -> None:
        """`height_m` is the robot's height: what hangs higher is not in its way. `step_m` is what
        it drives over."""
        if not 0 < height_m < 5 or not 0 <= step_m < height_m:
            raise ValueError("height_m must be above step_m, and below 5 m")
        self.memory, self.place = memory, memory.place
        self.height, self.step = height_m, step_m
        self.now = clock.time() if now is None else now
        self.doors = {d["id"]: d for d in memory.door_states(self.now)}
        self.things = {t["id"]: t for t in memory.all(self.now)}
        self.obstacles = [one for one in map(self._obstacle, self.things.values()) if one]
        self.floors = {level: self._floor(level) for level in sorted(
            {room.level for room in self.place.rooms})}

    # Making the cells

    def _obstacle(self, thing: dict[str, Any]) -> dict[str, Any] | None:
        if thing["status"] in ("gone", "never seen") or thing["inside"] or thing["on"] == "robot":
            return None
        w, h, d = thing["size"] or (UNSIZED_M,) * 3
        x, y, z = thing["position"]
        room = self.place.room_at(x, y, z)
        level = room.level if room else 0
        low = y - h / 2 - self.place.ground(level)
        if low >= self.height or low + h <= self.step:
            return None
        return {"id": thing["id"], "kind": thing["kind"], "level": level,
                "bottom_m": round(max(0.0, low), 3), "top_m": round(low + h, 3),
                "room": thing["room"], "on": thing["on"], "age_s": thing["age_s"],
                "certainty": thing["certainty"], "may_move": thing["facts"].get(
                    "may_move", {}).get("value"), "size_known": thing["size"] is not None,
                "_block": Block(thing["id"], (x, y, z), (w, h, d), _yaw(thing["rotation"]))}

    def _floor(self, level: int) -> Floor:
        rooms = [room for room in self.place.rooms if room.level == level]
        low = np.min([room.box[:2] for room in rooms], axis=0) - 2 * DOOR_M
        high = np.max([(r.box[0] + r.box[2], r.box[1] + r.box[3]) for r in rooms],
                      axis=0) + 2 * DOOR_M
        columns, rows = (int(math.ceil(v / CELL_M)) for v in high - low)
        if rows * columns > MOST_CELLS:
            raise ValueError("this place is too large for a floor plan of 5 cm cells")
        x = low[0] + (np.arange(columns) + 0.5) * CELL_M
        z = low[1] + (np.arange(rows) + 0.5) * CELL_M
        xs, zs = np.meshgrid(x, z)
        mask, solid = np.zeros((rows, columns), bool), np.zeros((rows, columns), bool)
        for room in rooms:
            mask |= _inside(room, xs, zs)
            for one, two in edges(room):
                solid |= _off(xs, zs, one, two) < WALL_M
        floor = Floor(level, self.place.ground(level), (float(low[0]), float(low[1])), mask, solid)
        for name, opening in zip(opening_ids(self.place), self.place.openings, strict=True):
            if opening.level != level or not _doorway(opening):
                continue
            along, across = (zs, xs) if opening.axis == "x" else (xs, zs)
            way = (along > opening.a) & (along < opening.b) & (abs(across - opening.c) < DOOR_M)
            mask |= way
            solid &= ~way
            if opening.y1 - max(0, opening.y0) < self.height or opening.y0 > self.step:
                solid |= way
            elif self.doors[name]["state"] != "open":
                floor.by.append((name, way & (abs(across - opening.c) < WALL_M + CELL_M / 2)))
        for one in self.obstacles:
            if one["level"] == level:
                block = one["_block"]
                flat = into(block, np.stack([xs, np.full_like(xs, block.middle[1]), zs], -1)
                            .reshape(-1, 3)).reshape(rows, columns, 3)
                floor.by.append((one["id"], (abs(flat[..., 0]) < block.size[0] / 2)
                                 & (abs(flat[..., 2]) < block.size[2] / 2)))
        return floor

    # Answering

    def floor(self, width_m: float = 0.0, room: str | None = None) -> dict[str, Any]:
        """The usable floor, for a robot of this width. In `rows`, "." is free, "#" is taken and
        a space is outside. The first row is the smallest z."""
        chosen = self._room(room) if room else None
        out = []
        for floor in self.floors.values():
            if chosen and floor.level != chosen.level:
                continue
            clear, rows, columns = floor.clear(), *floor.mask.shape
            free = (clear > 0) & (clear >= width_m / 2)
            mask, top, left = floor.mask, 0, 0
            if chosen:
                xs, zs = floor.middle(*np.mgrid[0:rows, 0:columns])
                mask = _inside(chosen, xs, zs)
                rows_in, columns_in = np.nonzero(mask)
                top, left = int(rows_in.min()), int(columns_in.min())
                cut = np.s_[top:rows_in.max() + 1, left:columns_in.max() + 1]
                mask, free = mask[cut], free[cut] & mask[cut]
            out.append({"level": floor.level, "floor_y": floor.ground,
                        "corner": [round(floor.corner[0] + left * CELL_M, 3),
                                   round(floor.corner[1] + top * CELL_M, 3)],
                        "free_m2": round(float(free.sum()) * CELL_M ** 2, 2),
                        "rows": ["".join(row) for row in np.where(
                            free, ".", np.where(mask, "#", " "))]})
        return {"cell_m": CELL_M, "width_m": width_m, "height_m": self.height, "levels": out,
                "doors": list(self.doors.values()), "unknown_doors": self.unknown_doors(),
                "in_the_way": [_told(o) for o in self.obstacles
                               if not chosen or o["room"] == chosen.id]}

    def unknown_doors(self) -> list[list[str]]:
        """Pairs of rooms that share a wall for which nobody said whether there is a door."""
        out = []
        for index, one in enumerate(self.place.rooms):
            for two in self.place.rooms[index + 1:]:
                if one.level != two.level or one.scanned and two.scanned:
                    continue
                shared = [(a, b) for a, b in edges(one) if _along(a, b, two)]
                if shared and not any(on_wall(o, a, b, one.level) for a, b in shared
                                      for o in self.place.openings):
                    out.append([one.id, two.id])
        return out

    def route(self, start: Any, to: Any, width_m: float, within_m: float | None = None,
              climbs: tuple[str, ...] = ("ramp", "lift")) -> dict[str, Any]:
        """A way from a position to a position, a thing or a room (by id or name).

        `status` is "found"; "blocked", with what is in the way; or "unknown", when it depends on
        a door that nobody measured. `within_m` is how near the end must be to the target: 0.1 m
        for a position and 0.8 m for a thing unless given. `climbs` names the kinds of stairs that
        the robot can use."""
        if not 0 < width_m < 5:
            raise ValueError("width_m is the robot's width in metres")
        begin = self._spot(start)
        goal, room, name = self._goal(to)
        reach = within_m if within_m is not None else 0.8 if name else 0.1
        first = self._level(begin)
        last = room.level if room else self._level(goal)
        legs = self._legs(first, last, climbs)
        if legs is None:
            return self._no("blocked", ["no ramp or lift between the levels" if not any(
                w.kind == "stairs" for w in self.place.stairs) else "only stairs lead there"], [])
        points, length, narrow, ways = [], 0.0, math.inf, []
        at = begin
        for level, foot, way, landing in [*legs, (last, goal, None, None)]:
            end = way is None
            made = self._walk(self.floors[level], at, foot, room if end else None, width_m,
                              reach if end else 0.4)
            if made["status"] != "found":
                return made
            points += made["path"]
            length, narrow = length + made["length_m"], min(narrow, made["narrowest_m"])
            if way:
                ways.append({"id": way.id, "kind": way.kind})
                if way.width_m < width_m:
                    return self._no("blocked", [], [way.id])
                if way.kind != "lift":
                    length += math.dist(foot, landing)
                at = landing
        used = self._doors_on(points)
        return {"status": "found", "path": points, "length_m": round(length, 2),
                "narrowest_m": round(narrow, 2), "doors": used, "stairs": ways,
                "short_of_m": made["short_of_m"], "in_the_way": [], "why": []}

    def _walk(self, floor: Floor, begin: Any, goal: Any, room: Room | None, width: float,
              reach: float) -> dict[str, Any]:
        real, weight = floor.clear(), None
        for skip in (False, True):
            clear = real
            if skip:
                # The way with the least to clear: doors and loose things before furniture.
                clear = floor.clear(skip=True)
                weight = np.where(real >= width / 2, 1.0, 30.0)
                for name, cells in floor.by:
                    if name in self.things and min(self.things[name]["size"] or (0, 0, 0)) > 0.4:
                        weight[distance_transform_edt(~cells) * CELL_M < width / 2] = 300.0
            path, short, cause = self._search(floor, clear, begin, goal, room, width, reach,
                                              weight)
            if path is None:
                if not skip:
                    why = cause
                    continue
                unknown = self.unknown_doors()
                words = [cause] + (["it is not known whether there is a door between "
                                    + " and ".join(pair) for pair in unknown])
                return self._no("unknown" if unknown else "blocked", words, [])
            if skip:
                tight = [cell for cell in path if real[cell] < width / 2]
                near = [name for name, cells in floor.by if self._touches(cells, tight, width)]
                return self._no("blocked", [why], near)
            straight = _pull(path, clear, width)
            middles = [floor.middle(*cell) for cell in straight]
            tight = min(clear[row, column] for row, column in path)
            return {"status": "found", "short_of_m": round(short, 2),
                    "path": [[round(float(x), 3), floor.ground, round(float(z), 3)]
                             for x, z in middles],
                    "length_m": sum(math.dist(a, b) for a, b in zip(middles, middles[1:],
                                                                    strict=False)),
                    "narrowest_m": 2 * float(tight)}
        raise AssertionError

    def _search(self, floor: Floor, clear: np.ndarray, begin: Any, goal: Any, room: Room | None,
                width: float, reach: float, weight: np.ndarray | None = None
                ) -> tuple[list | None, float, str]:
        fits = clear >= width / 2
        rows, columns = np.nonzero(fits)
        if not len(rows):
            return None, 0.0, "a robot this wide fits nowhere on this floor"
        xs, zs = floor.middle(rows, columns)
        off = np.hypot(xs - begin[0], zs - begin[1])
        start = int(off.argmin())
        if off[start] > max(0.15, width / 2):
            return None, 0.0, "the robot does not fit where it starts"
        number = np.full(fits.shape, -1)
        number[rows, columns] = np.arange(len(rows))
        cost = 1 + 0.4 * np.clip(1 - (clear[rows, columns] - width / 2) / 0.3, 0, 1)
        if weight is not None:
            cost *= weight[rows, columns]
        lines = []
        for down, right, far in ((0, 1, 1), (1, 0, 1), (1, 1, 2 ** .5), (1, -1, 2 ** .5)):
            r, c = rows + down, columns + right
            ok = (r < fits.shape[0]) & (c >= 0) & (c < fits.shape[1])
            a = np.nonzero(ok)[0]
            b = number[r[a], c[a]]
            a, b = a[b >= 0], b[b >= 0]
            lines.append((a, b, far * CELL_M * (cost[a] + cost[b]) / 2))
        a, b, far = (np.concatenate(v) for v in zip(*lines, strict=True))
        graph = coo_matrix((far, (a, b)), shape=(len(rows),) * 2).tocsr()
        cost_to, before = dijkstra(graph, directed=False, indices=start,
                                   return_predecessors=True)
        open_to = np.isfinite(cost_to)
        if room:
            open_to &= _inside(room, xs, zs)
        if not open_to.any():
            return None, 0.0, "nothing wide enough leads there"
        if goal is None:
            end, short = int(np.where(open_to, cost_to, np.inf).argmin()), 0.0
        else:
            left = np.where(open_to, np.hypot(xs - goal[0], zs - goal[1]), np.inf)
            end = int(left.argmin())
            short = float(left[end])
            if short > reach + CELL_M:
                return None, short, f"the nearest it gets is {short:.2f} m away"
            # Any cell that is near enough will do, so take the one that is soonest reached.
            if reach > 0.2:
                near = np.where(left <= max(reach, short), cost_to, np.inf)
                end = int(near.argmin())
                short = float(left[end])
        path = [end]
        while path[-1] != start:
            path.append(int(before[path[-1]]))
        return [(int(rows[i]), int(columns[i])) for i in reversed(path)], short, ""

    @staticmethod
    def _touches(cells: np.ndarray, path: list, width: float) -> bool:
        if not cells.any() or not path:
            return False
        off = distance_transform_edt(~cells) * CELL_M
        return min(off[cell] for cell in path) < width / 2 + CELL_M

    def _doors_on(self, points: list[list[float]]) -> list[dict[str, Any]]:
        out = []
        for name, opening in zip(opening_ids(self.place), self.place.openings, strict=True):
            if not _doorway(opening):
                continue
            across, along = (0, 2) if opening.axis == "x" else (2, 0)
            for a, b in zip(points, points[1:], strict=False):
                if a[1] != self.place.ground(opening.level) or (
                        (a[across] - opening.c) * (b[across] - opening.c) > 0) or (
                        a[across] == b[across]):
                    continue
                share = (opening.c - a[across]) / (b[across] - a[across])
                if opening.a < a[along] + share * (b[along] - a[along]) < opening.b:
                    out.append(self.doors[name])
                    break
        return out

    def _no(self, status: str, why: list[str], names: list[str]) -> dict[str, Any]:
        things = {o["id"]: o for o in self.obstacles}
        return {"status": status, "path": [], "length_m": None, "narrowest_m": None,
                "short_of_m": None, "stairs": [],
                "doors": [self.doors[n] for n in names if n in self.doors],
                "in_the_way": [_told(things[n]) for n in names if n in things],
                "why": [w for w in why if w] + [f"{n} is too narrow" for n in names
                                                if n not in self.doors and n not in things]}

    # What was asked for

    def _legs(self, first: int, last: int, climbs: tuple[str, ...]) -> list | None:
        """The stairs to take from one level to another: level, foot, stairs, foot above."""
        levels = {room.id: room.level for room in self.place.rooms}
        paths = {first: []}
        queue = [first]
        while queue:
            level = queue.pop(0)
            for way in self.place.stairs:
                if way.kind not in climbs:
                    continue
                for here, there in ((0, 1), (1, 0)):
                    beyond = levels[way.rooms[there]]
                    if levels[way.rooms[here]] == level and beyond not in paths:
                        paths[beyond] = [*paths[level],
                                         (level, way.feet[here], way, way.feet[there])]
                        queue.append(beyond)
        return paths.get(last)

    def _level(self, spot: Any) -> int:
        room = self.place.room_at(spot[0], spot[2] if len(spot) > 2 else 0.0, spot[1])
        return room.level if room else min(self.floors, key=abs)

    def _spot(self, spot: Any) -> tuple[float, float, float]:
        """A position as x, z and height."""
        if isinstance(spot, str) or len(spot) not in (2, 3):
            raise ValueError("a position is x, y, z in metres, or x, z on the ground level")
        if len(spot) == 2:
            return float(spot[0]), float(spot[1]), 0.0
        return float(spot[0]), float(spot[2]), float(spot[1])

    def _goal(self, to: Any) -> tuple[Any, Room | None, bool]:
        if not isinstance(to, str):
            return self._spot(to), None, False
        room = next((r for r in self.place.rooms if to in (r.id, r.name)), None)
        if room:
            return None, room, False
        middle, own = self.memory._middle(to)
        return (middle[0], middle[2], middle[1]), self.place.room_at(*middle), True

    def _room(self, name: str) -> Room:
        room = next((r for r in self.place.rooms if name in (r.id, r.name)), None)
        if room is None:
            raise ValueError(f"there is no room {name!r}")
        return room


def _told(one: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in one.items() if k[0] != "_"}


def _doorway(opening: Opening) -> bool:
    return opening.kind != "window"


def _inside(room: Room, xs: np.ndarray, zs: np.ndarray) -> np.ndarray:
    """Room.holds for many points at once."""
    inside, corners = np.zeros(xs.shape, bool), room.corners()
    for (ax, az), (bx, bz) in zip(corners, corners[1:] + corners[:1], strict=True):
        if az != bz:
            inside ^= ((az > zs) != (bz > zs)) & (xs < (bx - ax) * (zs - az) / (bz - az) + ax)
    return inside


def _off(xs: np.ndarray, zs: np.ndarray, one: Any, two: Any) -> np.ndarray:
    """How far points are from a line between two others."""
    (ax, az), (bx, bz) = one, two
    long = max(1e-9, (bx - ax) ** 2 + (bz - az) ** 2)
    t = np.clip(((xs - ax) * (bx - ax) + (zs - az) * (bz - az)) / long, 0, 1)
    return np.hypot(xs - ax - t * (bx - ax), zs - az - t * (bz - az))


def _along(one: Any, two: Any, room: Room) -> bool:
    """True when a wall runs along a wall of another room for at least 60 cm."""
    for a, b in edges(room):
        for i, j in ((0, 1), (1, 0)):
            if max(abs(one[i] - two[i]), abs(a[i] - b[i]), abs(one[i] - a[i]) - 0.2) < 0.05 and (
                    min(max(one[j], two[j]), max(a[j], b[j]))
                    - max(min(one[j], two[j]), min(a[j], b[j]))) > 0.6:
                return True
    return False


def _pull(path: list, clear: np.ndarray, width: float) -> list:
    """Leave out the corners of a path that a straight line makes needless."""
    out, at = [path[0]], 0
    while at < len(path) - 1:
        step = len(path) - 1
        while step > at + 1 and not _straight(path[at], path[step], clear, width):
            step = at + max(1, (step - at) * 3 // 4)
        out.append(path[step])
        at = step
    return out


def _straight(a: Any, b: Any, clear: np.ndarray, width: float) -> bool:
    count = 2 * max(abs(a[0] - b[0]), abs(a[1] - b[1])) + 1
    rows = np.rint(np.linspace(a[0], b[0], count)).astype(int)
    columns = np.rint(np.linspace(a[1], b[1], count)).astype(int)
    return bool((clear[rows, columns] >= width / 2).all())


def _yaw(rotation: Any) -> float:
    if not rotation:
        return 0.0
    w, x, y, z = rotation
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + x * x))


__all__ = ["CELL_M", "Space"]
