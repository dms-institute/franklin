# SPDX-License-Identifier: Apache-2.0
"""A place in the squares that the drawing engine (web/house-plan.js) works in."""

from __future__ import annotations

from typing import Any

from .place import Place
from .systems import stopped

ACROSS = 24  # The engine's plan is always this many squares wide. Their size is `unit`.
FITTED = frozenset(
    {"ac", "furnace", "heater", "panel", "shower", "sink", "tap", "toilet", "washer"}
)


def drawing(place: Place) -> dict[str, Any]:
    left = min(room.box[0] for room in place.rooms)
    top = min(room.box[1] for room in place.rooms)
    wide = max(room.box[0] + room.box[2] for room in place.rooms) - left
    deep = max(room.box[1] + room.box[3] for room in place.rooms) - top
    # A place much deeper than wide keeps margins at the sides, so that it still fits a screen.
    unit = max(wide, deep / 1.2) / ACROSS
    left -= (unit * ACROSS - wide) / 2
    dead = stopped(place)
    rooms = []
    for room in place.rooms:
        parts = [part for part in place.parts if part.room == room.id]
        lights = [part for part in parts if part.kind == "light"]
        x, y, w, d = room.box
        rooms.append({
            "id": room.id, "name": room.name, "use": room.use, "real": room.scanned,
            "box": [(x - left) / unit, (y - top) / unit, w / unit, d / unit],
            "floor": {"wood": "wood oak", "tile": "tile sage", "stone": "tile teal"}[room.floor],
            "lamp": "" if not lights else
                    "on" if any(part.id not in dead for part in lights) else "off",
            "gear": [[part.kind, *part.at, part.id] for part in parts if part.kind in FITTED],
            "units": [{"id": unit_.id, "name": unit_.name, "kind": unit_.kind,
                       "box": list(unit_.box), "zones": []} for unit_ in room.storage],
        })
    openings = []
    for opening in place.openings:
        row = opening.model_dump(mode="json", exclude_none=True)
        across, along = (left, top) if opening.axis == "x" else (top, left)
        row |= {"c": opening.c - across, "a": opening.a - along, "b": opening.b - along,
                "full": opening.kind == "wide" and opening.y1 > place.ceiling_m - 0.05}
        openings.append(row)
    things = [thing.model_dump(mode="json") | {"x": thing.x - left, "z": thing.z - top}
              for thing in place.things]
    return {
        "rooms": rooms, "rows": deep / unit, "origin": [left, top],
        "real": {"unit": unit, "high": place.ceiling_m, "openings": openings, "things": things},
    }
