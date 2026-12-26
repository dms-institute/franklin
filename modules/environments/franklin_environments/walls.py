# SPDX-License-Identifier: Apache-2.0
"""Moving a wall by hand, with everything that hangs on it. Slanted walls are not moved."""

from __future__ import annotations

from typing import Any

from .place import Place, Room, parse

SAME_M = 0.15  # Rooms on both sides of a wall may give its position a little differently.
NARROWEST_M = 0.4


def _edges(room: Room) -> list[dict[str, Any]]:
    ring, made = room.corners(), []
    middle = [sum(corner[k] for corner in ring) / len(ring) for k in (0, 1)]
    for i, (one, two) in enumerate(zip(ring, ring[1:] + ring[:1], strict=True)):
        for k, axis in enumerate("xz"):
            if abs(one[k] - two[k]) > 0.01 or abs(one[1 - k] - two[1 - k]) < 0.02:
                continue
            a, b = sorted((one[1 - k], two[1 - k]))
            spot = [0.0, 0.0]
            spot[k], spot[1 - k] = one[k] + 0.03, (a + b) / 2
            above = room.holds(*spot) if room.outline else middle[k] > one[k]
            made.append({"room": room.id, "corner": i, "axis": axis, "c": one[k], "a": a, "b": b,
                         "side": 1 if above else -1})
    return made


def lines(place: Place, level: int) -> list[dict[str, Any]]:
    """The walls of a level. The edges in one wall have to move together."""
    edges = [edge for room in place.rooms if room.level == level for edge in _edges(room)]
    group = list(range(len(edges)))
    for i, one in enumerate(edges):
        for j, two in enumerate(edges[:i]):
            if (one["axis"] == two["axis"] and one["side"] != two["side"]
                    and abs(one["c"] - two["c"]) <= SAME_M
                    and min(one["b"], two["b"]) - max(one["a"], two["a"]) > 0.05):
                old, new = group[i], group[j]
                group = [new if g == old else g for g in group]
    made = []
    for key in sorted(set(group)):
        own = [edge for edge, g in zip(edges, group, strict=True) if g == key]
        made.append({"axis": own[0]["axis"], "level": level,
                     "c": round(sum(edge["c"] for edge in own) / len(own), 4),
                     "a": min(edge["a"] for edge in own), "b": max(edge["b"] for edge in own),
                     "rooms": sorted({edge["room"] for edge in own}), "edges": own})
    return made


def move(place: Place, axis: str, c: float, at: float, to: float, level: int = 0) -> Place:
    """The place with one wall moved: the one across `axis` at `c`, at `at` along it, to `to`.

    The rooms on both sides change, and its doors, windows, sheets and what hangs on it go along.
    Everything else stays where it was measured."""
    near = [line for line in lines(place, level) if line["axis"] == axis
            and abs(line["c"] - c) <= SAME_M and line["a"] - 0.05 <= at <= line["b"] + 0.05]
    if not near:
        raise ValueError("there is no straight wall there")
    line = min(near, key=lambda one: abs(one["c"] - c))
    k, by = "xz".index(axis), round(to - line["c"], 4)
    data = place.as_dict()
    old = {room.id: room for room in place.rooms}
    rooms = {room["id"]: room for room in data["rooms"]}
    new: dict[str, list[float]] = {}
    for name in line["rooms"]:
        ring = [list(corner) for corner in old[name].corners()]
        for index in {spot % len(ring) for edge in line["edges"] if edge["room"] == name
                      for spot in (edge["corner"], edge["corner"] + 1)}:
            ring[index][k] = round(ring[index][k] + by, 4)
        lows, highs = ([pick(corner[n] for corner in ring) for n in (0, 1)] for pick in (min, max))
        box = [*lows, *(round(high - low, 4) for low, high in zip(lows, highs, strict=True))]
        before = old[name].box
        if box[2 + k] < NARROWEST_M or (min(before[k], before[k] + before[2 + k]) != box[k]
                                        and box[k] > before[k] + before[2 + k] - NARROWEST_M):
            raise ValueError(f"{old[name].name} would be too narrow")
        rooms[name]["box"] = new[name] = box
        if old[name].outline:
            rooms[name]["outline"] = ring
        for kept in rooms[name].get("storage", []):
            wide = min(100.0, kept["box"][2 + k] * before[2 + k] / box[2 + k])
            spot = _share(kept["box"][k], before, box, k)
            kept["box"][2 + k], kept["box"][k] = wide, max(0.0, min(spot, 100 - wide))
    for one in [*data.get("parts", []), *data.get("sensors", [])]:
        if one["room"] in new and one.get("at"):
            spot = _share(one["at"][k], old[one["room"]].box, new[one["room"]], k)
            one["at"][k] = max(0.0, min(100.0, spot))

    def beside(where: float, along: float, slack: float) -> bool:
        return (abs(where - line["c"]) < slack
                and line["a"] - 0.05 <= along <= line["b"] + 0.05)

    for one in data.get("openings", []):
        if one.get("level", 0) != level:
            continue
        if one["axis"] == axis and beside(one["c"], (one["a"] + one["b"]) / 2, 0.3):
            one["c"] = round(one["c"] + by, 4)
        elif one["axis"] != axis and line["a"] - 0.05 <= one["c"] <= line["b"] + 0.05 \
                and min(one["b"], max(to, line["c"])) - max(one["a"], min(to, line["c"])) > 0.02:
            raise ValueError("a door or window of another wall is in the way")
    letters = "xz"
    for thing in data.get("things", []):
        if thing.get("hung") and thing["room"] in new and beside(
                thing[letters[k]], thing[letters[1 - k]], 0.3):
            thing[letters[k]] = round(thing[letters[k]] + by, 4)
    ground = place.ground(level)
    for sheet in data.get("sheets", []):
        spot = sheet["position"]
        if beside(spot[2 * k], spot[2 - 2 * k], 0.12) and 0 <= spot[1] - ground < place.ceiling_m \
                and sheet["id"] <= 180:
            spot[2 * k] = round(spot[2 * k] + by, 4)
    return parse(data)


def _share(percent: float, before: tuple[float, ...], after: list[float], k: int) -> float:
    """A share of the old room as a share of the new one, for the same spot in the place."""
    return round((before[k] + percent / 100 * before[2 + k] - after[k]) / after[2 + k] * 100, 3)
