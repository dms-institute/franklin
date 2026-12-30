# SPDX-License-Identifier: Apache-2.0
"""The memory in a few lines of text, short enough for a language model to read at every step."""

from __future__ import annotations

import math
import time as clock
from typing import Any

from .memory import MOVES_H, OTHERWISE_H, Memory, group

STAYS_H = 1000  # Kinds that move less often than this are furniture, and share one line.


def summary(memory: Memory, room: str | None = None, around: Any = None, within_m: float = 1.5,
            most: int = 1500, now: float | None = None) -> str:
    """A room, or what is around a thing or position, or else the whole place, in at most `most`
    characters. What does not fit is counted. Positions are x, y (up), z in metres."""
    now = clock.time() if now is None else now
    if room and around is not None:
        raise ValueError("ask for a room or for what is around something, not both")
    if not 200 <= most <= 100_000:
        raise ValueError("most is between 200 and 100000 characters")
    place, doors = memory.place, memory.door_states(now)
    if around is not None:
        made = memory.near(around, within_m, now)
        things = made["things"] + made["gone"]
        if isinstance(around, str):
            known = memory.where(around, now)["answers"]
            things = known[:3] + [t for t in things if t["id"] not in {k["id"] for k in known[:3]}]
        title = f"Within {within_m:g} m of {around if isinstance(around, str) else _at(around)}"
        doors = []
    else:
        things = memory.all(now)
        if room:
            chosen = next((r for r in place.rooms if room in (r.id, r.name)), None)
            if chosen is None:
                raise ValueError(f"there is no room {room!r}")
            things = [t for t in things if t["room"] == chosen.id]
            title = chosen.name
            doors = [d for d, o in zip(doors, place.openings, strict=True) if _beside(o, chosen)]
        else:
            title = place.name
    lines = [f"{title}:"]
    shown = [f"{d['id']} {d['state']}" + ("" if d["age_s"] is None else f" ({_ago(d['age_s'])})")
             for d in doors if d["kind"] != "window"]
    if shown:
        lines.append("Doors: " + ", ".join(shown[:12]) + ".")
    loose = [t for t in things if t["moves"] or t["facts"] or t["status"] == "gone"
             or MOVES_H.get(group(t["kind"]), OTHERWISE_H) < STAYS_H]
    if around is None:
        order = ["seen", "not seen lately", "gone", "never seen"]
        loose.sort(key=lambda t: (order.index(t["status"]), -t["certainty"]))
    names = {t["id"] for t in loose}
    still = [t for t in things if t["id"] not in names]
    rows = [_line(t, room is None) for t in loose]
    if still:
        rows.append("Furniture: " + ", ".join(
            f"{t['id']} {_at(t['position'])}" for t in still[:20]) + (
                f" and {len(still) - 20} more" if len(still) > 20 else "") + ".")
    if not rows:
        rows = ["Nothing is known to be here."]
    size = len("\n".join(lines)) + 40
    for index, row in enumerate(rows):
        size += len(row) + 1
        if size > most:
            lines.append(f"And {len(rows) - index} more lines that did not fit.")
            break
        lines.append(row)
    return "\n".join(lines)


def _line(thing: dict[str, Any], rooms: bool) -> str:
    name = thing["id"] + (f" \"{thing['name']}\"" if thing["name"] else "")
    known = [f"{fact['value']:g} kg" if key == "weight_kg" else
             key.replace("_", " ") if fact["value"] else f"not {key.replace('_', ' ')}"
             for key, fact in thing["facts"].items()]
    facts = f" [{', '.join(known)}]" if known else ""
    if thing["status"] == "never seen":
        return f"{name}: never seen{facts}"
    if thing["status"] == "gone":
        return (f"{name}: GONE from {_at(thing['was_at'])}, last seen there "
                f"{_ago(thing['age_s'])}{facts}")
    where = (f"in {thing['inside']} " if thing["inside"] else f"on {thing['on']} "
             if thing["on"] else "") + f"at {_at(thing['position'])}"
    if rooms and thing["room"]:
        where += f", {thing['room']}"
    sure = f"{100 * thing['certainty']:.0f}% sure"
    if thing["status"] == "not seen lately":
        sure = "NOT SEEN LATELY, " + sure
    if thing.get("may_be"):
        sure += f", may be {' or '.join(thing['may_be'])}"
    if thing.get("may_be_swapped_with"):
        sure += f", looks like {' and '.join(thing['may_be_swapped_with'])} and may be swapped"
    return f"{name}: {where}, {_ago(thing['age_s'])}, {sure}{facts}"


def _beside(opening: Any, room: Any) -> bool:
    from .sight import edges, on_wall

    return any(on_wall(opening, a, b, room.level) for a, b in edges(room))


def _at(spot: Any) -> str:
    return "(" + " ".join(f"{v:.2f}" for v in spot) + ")"


def _ago(seconds: float) -> str:
    for size, word in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= 1.5 * size:
            return f"{math.floor(seconds / size + 0.5)} {word} ago"
    return f"{seconds:.0f} s ago"
