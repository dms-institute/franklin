# SPDX-License-Identifier: Apache-2.0
"""A place in the squares that the drawing engine (web/house-plan.js) works in."""

from __future__ import annotations

from math import hypot
from typing import Any

from .place import Place, Room, Stairs
from .systems import stopped

ACROSS = 24  # The engine's plan is always this many squares wide. Their size is `unit`.
FITTED = frozenset(
    {"ac", "furnace", "heater", "panel", "shower", "sink", "tap", "toilet", "washer"}
)


Box = tuple[float, float, float, float]


def _daylight(place: Place, room: Room) -> bool:
    """True when a window or glass door is on one of the room's walls."""
    x, y, w, d = room.box
    for one in place.openings:
        sides, start, end = ((x, x + w), y, y + d) if one.axis == "x" else ((y, y + d), x, x + w)
        if room.outline:
            k = 0 if one.axis == "x" else 1
            sides = tuple(corner[k] for corner in room.outline)
        if one.level == room.level and one.kind in ("window", "patio") \
                and min(abs(one.c - side) for side in sides) < 0.2 \
                and one.a < end and one.b > start:
            return True
    # Windows are made up for a room that was not measured.
    return not (room.scanned or room.outline)


def pieces(room: Room) -> list[Box]:
    """An outlined room as rectangles, the largest first. Along a slanted wall they are a little
    too large, because that wall is drawn on its own and hides what is behind it."""
    if not room.outline:
        return [room.box]
    xs, zs = (sorted({round(corner[k], 3) for corner in room.outline}) for k in (0, 1))
    grid = {}
    for i, (x0, x1) in enumerate(zip(xs, xs[1:], strict=False)):
        for j, (z0, z1) in enumerate(zip(zs, zs[1:], strict=False)):
            inside = sum(room.holds(x0 + (x1 - x0) * (a + 0.5) / 7, z0 + (z1 - z0) * (b + 0.5) / 7)
                         for a in range(7) for b in range(7))
            grid[i, j] = inside >= 17
    found: list[Box] = []
    while any(grid.values()):  # The largest rectangle of free cells, again and again.
        best, cells = 0.0, (0, 0, 0, 0)
        for (i, j), free in grid.items():
            last = len(zs) - 1
            for i1 in range(i, len(xs) - 1) if free else ():
                down = j
                while down < last and grid[i1, down]:
                    down += 1
                last = min(last, down)
                area = (xs[i1 + 1] - xs[i]) * (zs[last] - zs[j])
                if last > j and area > best:
                    best, cells = area, (i, j, i1 + 1, last)
        if not best:
            break
        i, j, i1, j1 = cells
        found.append((xs[i], zs[j], xs[i1] - xs[i], zs[j1] - zs[j]))
        grid |= {(a, b): False for a in range(i, i1) for b in range(j, j1)}
    return found or [room.box]


def slants(place: Place, rooms: list[Room]) -> list[dict[str, Any]]:
    """The walls that run along neither side of the plan, each once."""
    made: list[dict[str, Any]] = []
    for room in rooms:
        ring = room.corners()
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            long = hypot(b[0] - a[0], b[1] - a[1])
            if min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 0.01:
                continue
            middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            if any(hypot(middle[0] - (one["from"][0] + one["to"][0]) / 2,
                         middle[1] - (one["from"][1] + one["to"][1]) / 2) < 0.1 for one in made):
                continue
            # Left of the way from a to b, seen from above with z down the page.
            off = (-(b[1] - a[1]) / long * 0.15, (b[0] - a[0]) / long * 0.15)
            sides = [next((other for other in rooms if other.use != "yard" and other.holds(
                middle[0] + sign * off[0], middle[1] + sign * off[1])), None) for sign in (-1, 1)]
            made.append({"from": a, "to": b, "low": sides[0] and sides[0].id,
                         "high": sides[1] and sides[1].id})
    return made


def climbs(place: Place, level: int) -> list[dict[str, Any]]:
    """The stairs, ramps and lifts that start or end on a level, as seen there."""
    rooms = {room.id: room for room in place.rooms}

    def one(way: Stairs) -> dict[str, Any] | None:
        ends = sorted(zip(way.rooms, way.feet, strict=True),
                      key=lambda end: place.ground(rooms[end[0]].level))
        levels = [rooms[end[0]].level for end in ends]
        if level not in levels:
            return None
        up = levels[0] == level
        there = ends[1] if up else ends[0]
        rise = place.ground(levels[1]) - place.ground(levels[0])
        return {"id": way.id, "name": way.name, "kind": way.kind, "up": up, "rise": rise,
                "foot": ends[0][1], "head": ends[1][1], "wide": way.width_m,
                "steps": way.steps or max(1, round(rise / 0.18)),
                "room": (ends[0] if up else ends[1])[0], "to": there[0]}

    return [made for way in place.stairs if (made := one(way))]


def drawings(place: Place) -> list[dict[str, Any]]:
    """Every level from the lowest up, each with its drawing. They share one frame."""
    names = {one.level: one.name for one in place.levels}
    return [{"level": level, "name": names.get(level, f"Level {level}"), "y": place.ground(level),
             "drawing": drawing(place, level)}
            for level in sorted({room.level for room in place.rooms})]


def _parted(room: Room, row: dict[str, Any], left: float, top: float, unit: float,
            ) -> dict[str, Any]:
    """What an outlined room adds: its rectangles, each with what stands in it, and its sides.
    Nothing is made up in such a room, as in one that was scanned."""
    parts: list[dict[str, Any]] = [
        {"box": [(x - left) / unit, (z - top) / unit, w / unit, d / unit], "gear": [], "units": []}
        for x, z, w, d in pieces(room)]
    bx, bz, bw, bd = row["box"]

    def home(x: float, z: float) -> dict[str, Any]:
        return min(parts, key=lambda part: max(part["box"][0] - x, x - part["box"][0]
                                               - part["box"][2], 0)
                   + max(part["box"][1] - z, z - part["box"][1] - part["box"][3], 0))

    for kind, across, down, part_id in row["gear"]:
        x, z = bx + bw * across / 100, bz + bd * down / 100
        part = home(x, z)
        px, pz, pw, pd = part["box"]
        part["gear"].append([kind, (x - px) / pw * 100, (z - pz) / pd * 100, part_id])
    for kept in row["units"]:
        ux, uz, uw, ud = kept["box"]
        part = home(bx + bw * (ux + uw / 2) / 100, bz + bd * (uz + ud / 2) / 100)
        px, pz, pw, pd = part["box"]
        part["units"].append(kept | {"box": [
            (bx + bw * ux / 100 - px) / pw * 100, (bz + bd * uz / 100 - pz) / pd * 100,
            bw * uw / pw, bd * ud / pd]})
    ring = [[x - left, z - top] for x, z in room.corners()]
    return {"real": True, "pieces": parts, "outline": ring}


def main_level(place: Place) -> int:
    return min((room.level for room in place.rooms), key=lambda level: (level < 0, abs(level)))


def drawing(place: Place, level: int | None = None) -> dict[str, Any]:
    level = main_level(place) if level is None else level
    left = min(room.box[0] for room in place.rooms)
    top = min(room.box[1] for room in place.rooms)
    wide = max(room.box[0] + room.box[2] for room in place.rooms) - left
    deep = max(room.box[1] + room.box[3] for room in place.rooms) - top
    # A place much deeper than wide keeps margins at the sides, so that it still fits a screen.
    unit = max(wide, deep / 1.2) / ACROSS
    left -= (unit * ACROSS - wide) / 2
    dead = stopped(place)
    shown = [room for room in place.rooms if room.level == level]
    rooms: list[dict[str, Any]] = []
    for room in shown:
        parts = [part for part in place.parts if part.room == room.id]
        lights = [part for part in parts if part.kind == "light"]
        x, y, w, d = room.box
        rooms.append({
            "id": room.id, "name": room.name, "use": room.use, "real": room.scanned,
            "box": [(x - left) / unit, (y - top) / unit, w / unit, d / unit],
            "floor": {"wood": "wood oak", "tile": "tile sage", "stone": "tile teal"}[room.floor],
            "paint": (room.paint or "")[1:],
            # A room with no daylight and no light recorded would be black. Its lamp is drawn on.
            "lamp": ("" if _daylight(place, room) else "on") if not lights else
                    "on" if any(part.id not in dead for part in lights) else "off",
            "gear": [[part.kind, *part.at, part.id] for part in parts if part.kind in FITTED],
            "units": [{"id": unit_.id, "name": unit_.name, "kind": unit_.kind,
                       "box": list(unit_.box), "zones": []} for unit_ in room.storage],
        })
        if room.outline:
            rooms[-1] |= _parted(room, rooms[-1], left, top, unit)
    openings = []
    for opening in place.openings:
        if opening.level != level:
            continue
        row = opening.model_dump(mode="json", exclude_none=True)
        across, along = (left, top) if opening.axis == "x" else (top, left)
        row |= {"c": opening.c - across, "a": opening.a - along, "b": opening.b - along,
                "full": opening.kind == "wide" and opening.y1 > place.ceiling_m - 0.05}
        openings.append(row)
    here = {room.id for room in shown}
    things = [thing.model_dump(mode="json") | {"x": thing.x - left, "z": thing.z - top}
              for thing in place.things if thing.room in here]

    def moved(spot: tuple[float, float]) -> list[float]:
        return [spot[0] - left, spot[1] - top]

    more: dict[str, Any] = {name: rows for name, rows in (
        ("slants", [one | {"from": moved(one["from"]), "to": moved(one["to"])}
                    for one in slants(place, shown)]),
        ("stairs", [one | {"foot": moved(one["foot"]), "head": moved(one["head"])}
                    for one in climbs(place, level)])) if rows}
    levels = {room.level for room in place.rooms}
    more |= {name: True for name, there in (("under", min(levels) < level),
                                            ("over", max(levels) > level)) if there}
    return {
        "rooms": rooms, "rows": deep / unit, "origin": [left, top],
        "real": {"unit": unit, "high": place.ceiling_m, "openings": openings, "things": things}
        | more,
    }
