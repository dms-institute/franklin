# SPDX-License-Identifier: Apache-2.0
"""Water pressure at the taps and heat lost through the walls, on Franklin's own relations.

Both follow the rule of physics.py: what the file does not declare is listed as missing. A place
that declares nothing about pipes or walls gets no answer here and no complaint either.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from physical_agent.fel.stdlib.fluid import LIBRARY as FLUID
from physical_agent.fel.stdlib.thermal import LIBRARY as THERMAL

from .place import Part, Place, Room

WATER_KG_M3, WATER_PA_S = 999.1, 1.138e-3  # At 15 degrees C.
AIR_KG_M3, AIR_J_KGK = 1.204, 1006.0  # At 20 degrees C and sea level.
GRAVITY = 9.80665
OUTLETS = frozenset({"sink", "toilet", "shower", "washer", "tap", "sprinkler"})
STEP = 0.05  # Metres between the points at which a wall or floor is asked what is behind it.


def _solve(library: Any, name: str, **values: float) -> float:
    made = library.relations[name].evaluate(values)
    if not made["ok"]:
        raise ValueError(made["reason"])
    return made["value"]


def pipe_drop(part: Part, flow_m3_s: float) -> dict[str, Any]:
    """Pressure lost in the pipe that feeds a part."""
    pipe = part.pipe
    if flow_m3_s <= 0:
        return {"part": part.id, "drop_kpa": 0.0, "velocity_m_s": 0.0, "regime": "still"}
    bore = pipe.bore_mm / 1000
    speed = _solve(FLUID, "pipe_velocity", flow_m3_s=flow_m3_s, diameter_m=bore)
    water = {"density_kg_m3": WATER_KG_M3, "velocity_m_s": speed}
    reynolds = _solve(FLUID, "reynolds_number", **water, diameter_m=bore,
                      viscosity_pa_s=WATER_PA_S)
    if reynolds < 2300:
        regime = "laminar"
        drop = _solve(FLUID, "laminar_pressure_drop", viscosity_pa_s=WATER_PA_S,
                      length_m=pipe.length_m, flow_m3_s=flow_m3_s, diameter_m=bore,
                      reynolds=reynolds)
    else:
        # Between the two regimes neither law holds. The rough one, at its lowest valid Reynolds
        # number, gives the larger loss.
        regime = "turbulent" if reynolds >= 4000 else "between"
        friction = _solve(FLUID, "darcy_friction_factor", roughness_m=pipe.roughness_mm / 1000,
                          diameter_m=bore, reynolds=max(reynolds, 4000.0))
        drop = _solve(FLUID, "darcy_pressure_drop", friction_factor=friction,
                      length_m=pipe.length_m, diameter_m=bore, **water)
    if pipe.fittings_k:
        drop += _solve(FLUID, "minor_loss", loss_coefficient=pipe.fittings_k, **water)
    return {"part": part.id, "drop_kpa": drop / 1000, "velocity_m_s": speed, "regime": regime}


def _ways(place: Place, parts: dict[str, Part], end: Part) -> list[list[Part]]:
    """Every way water reaches a part, from the part back to where a pressure is held."""
    done, line = [], [[end]]
    while line:
        way = line.pop()
        if way[-1].pressure_kpa is not None and way[-1] is not end:
            done.append(way)
            continue
        feeds = [parts[one] for one in way[-1].fed_by if parts[one].layer == "water"]
        if not feeds:
            done.append(way)
        line += [[*way, feed] for feed in feeds]
    return done


def _height(place: Place, part: Part) -> float | None:
    if part.height_m is None:
        return None
    return part.height_m + place.ground(next(r.level for r in place.rooms if r.id == part.room))


def water(place: Place, running: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """The pressure left at each outlet. Each runs alone, or with everything in `running`.

    Water that comes two ways, hot and cold, is worked out for each way as if all of it came
    that way."""
    parts = {part.id: part for part in place.parts}
    if not any(part.pipe or part.pressure_kpa is not None for part in place.parts):
        return []
    together = list(dict.fromkeys(running or ()))
    if unknown := [one for one in together
                   if one not in parts or parts[one].kind not in OUTLETS]:
        raise ValueError(f"not a water outlet: {', '.join(unknown)}")
    ways = {part.id: _ways(place, parts, part) for part in place.parts if part.kind in OUTLETS}
    rows = []
    for name, own in ways.items():
        for way in own:
            open_now = [name, *(one for one in together if one != name)]
            rows.append(_outlet(place, parts, ways, way, open_now))
    return rows


def _outlet(place: Place, parts: dict[str, Part], ways: dict[str, list[list[Part]]],
            way: list[Part], open_now: list[str]) -> dict[str, Any]:
    end, source, pipes = way[0], way[-1], way[:-1]
    missing = [f"{one.id}.pipe" for one in pipes if one.pipe is None]
    missing += [f"{one}.flow_l_min" for one in open_now if parts[one].flow_l_min is None]
    missing += [f"{one.id}.height_m" for one in (end, source) if one.height_m is None]
    if source.pressure_kpa is None or len(way) == 1:
        missing.append(f"{source.id}.pressure_kpa" if len(way) > 1 else f"{end.id}.fed_by")
    # What passes through is measured cold: nothing is known about a heater's or filter's insides.
    inside = [one.id for one in way[1:-1] if one.kind in ("heater", "waterfilter")]
    row: dict[str, Any] = {
        "outlet": end.id, "source": source.id, "by": [one.id for one in reversed(way)],
        "running": open_now, "kpa": None, "still_kpa": None, "needs_kpa": end.needs_kpa,
        "pipes": [], "not_counted": inside, "missing": missing, "verdict": "missing",
        "evidence": "missing"}
    if missing:
        return row
    rise = _height(place, end) - _height(place, source)
    row["still_kpa"] = source.pressure_kpa - WATER_KG_M3 * GRAVITY * rise / 1000
    left = row["still_kpa"]
    for pipe in reversed(pipes):
        # An open outlet uses this pipe when any of its ways leads through it.
        flow = sum(parts[one].flow_l_min for one in open_now
                   if one == end.id or any(pipe in other[:-1] for other in ways[one]))
        row["pipes"].append(pipe_drop(pipe, flow / 60000))
        left -= row["pipes"][-1]["drop_kpa"]
    row |= {"kpa": left, "evidence": "computed", "verdict": "ok"}
    if left <= 0:  # This much water cannot flow. How much can is a different question.
        row |= {"verdict": "short"}
    elif end.needs_kpa and left < end.needs_kpa:
        row["verdict"] = "low"
    return row


def _warm(room: Room) -> bool:
    return room.use != "yard" if room.heated is None else room.heated


def _behind(place: Place, x: float, z: float, level: int) -> bool:
    return any(room.level == level and _warm(room) and room.holds(x, z) for room in place.rooms)


def _walls(place: Place, room: Room) -> dict[str, float]:
    """Square metres of wall, window and door between a room and the cold."""
    areas = {"wall": 0.0, "window": 0.0, "door": 0.0}
    corners = room.corners()
    for (ax, az), (bx, bz) in zip(corners, corners[1:] + corners[:1], strict=True):
        long = math.hypot(bx - ax, bz - az)
        if long < 1e-6:
            continue
        count = max(1, round(long / STEP))
        # The side of the line that lies outside this room.
        nx, nz = (bz - az) / long, -(bx - ax) / long
        if room.holds((ax + bx) / 2 + nx * 0.01, (az + bz) / 2 + nz * 0.01):
            nx, nz = -nx, -nz
        for i in range(count):
            t = (i + 0.5) / count
            x, z = ax + (bx - ax) * t, az + (bz - az) * t
            # A wall can be up to 40 cm thick when both rooms were measured inside.
            if any(_behind(place, x + nx * far, z + nz * far, room.level)
                   for far in (0.05, 0.2, 0.4)):
                continue
            wide, left = long / count, place.ceiling_m
            for hole in place.openings:
                across, along = (x, z) if hole.axis == "x" else (z, x)
                facing = abs(nx if hole.axis == "x" else nz) > 0.9
                if (hole.level == room.level and facing and abs(across - hole.c) < 0.3
                        and hole.a <= along <= hole.b):
                    high = max(0.0, min(hole.y1, place.ceiling_m) - hole.y0)
                    glass = hole.kind in ("window", "patio")
                    areas["window" if glass else "door"] += wide * min(high, left)
                    left -= min(high, left)
            areas["wall"] += wide * left
    return areas


def _flat(place: Place, room: Room) -> dict[str, float]:
    """The room's floor area, and how much has nothing warm above or below it."""
    x0, z0, w, d = room.box
    nx, nz = (max(1, round(side / (2 * STEP))) for side in (w, d))
    cell = w * d / nx / nz
    made = {"area": 0.0, "roof": 0.0, "floor": 0.0}
    for i in range(nx):
        for j in range(nz):
            x, z = x0 + w * (i + 0.5) / nx, z0 + d * (j + 0.5) / nz
            if room.holds(x, z):
                made["area"] += cell
                made["roof"] += cell * (not _behind(place, x, z, room.level + 1))
                made["floor"] += cell * (not _behind(place, x, z, room.level - 1))
    return made


def heat(place: Place) -> dict[str, Any] | None:
    """Heat lost in steady cold, for each heated room. None when the file has no `shell`."""
    shell = place.shell
    if shell is None:
        return None
    unsure = [f"{room.id}.heated" for room in place.rooms
              if room.heated is None and room.use == "garage"]
    rows, gaps = [], set(unsure)
    inside, outside, ground = shell.inside_c, shell.outside_c, shell.ground_c
    lowest = min(room.level for room in place.rooms)
    for room in place.rooms:
        if not _warm(room):
            continue
        flat = _flat(place, room)
        areas = _walls(place, room) | {"roof": flat["roof"], "floor": flat["floor"]}
        lost, missing = {}, []
        for what, area in areas.items():
            if area < 0.01:
                continue
            earth = what == "floor" and room.level == lowest  # Not a floor over a cold room.
            u, cold = getattr(shell, f"{what}_u"), ground if earth else outside
            need = {f"shell.{what}_u": u, "shell.inside_c": inside,
                    f"shell.{'ground_c' if earth else 'outside_c'}": cold}
            gone = [name for name, value in need.items() if value is None]
            missing += gone
            if not gone:
                lost[what] = _solve(THERMAL, "convection_heat_flow", coefficient_w_m2k=u,
                                    area_m2=area, delta_t_k=inside - cold)
        need = {"shell.air_changes_h": shell.air_changes_h, "shell.inside_c": inside,
                "shell.outside_c": outside}
        gone = [name for name, value in need.items() if value is None]
        missing += gone
        if not gone:
            lost["air"] = _solve(
                FLUID, "coolant_heat_removed", density_kg_m3=AIR_KG_M3,
                flow_m3_s=flat["area"] * place.ceiling_m * shell.air_changes_h / 3600,
                specific_heat_j_kgk=AIR_J_KGK, delta_t_k=inside - outside)
        missing = list(dict.fromkeys(missing))
        gaps.update(missing)
        rows.append({"room": room.id, "watts": sum(lost.values()) if lost else None,
                     "by": lost, "areas_m2": areas, "missing": missing,
                     "evidence": "missing" if missing else "computed"})
    known = [row["watts"] for row in rows if row["watts"] is not None]
    return {"rooms": rows, "watts": sum(known) if known else None, "missing": sorted(gaps),
            # With something missing, the sum is only what is known so far.
            "at_least": bool(gaps), "evidence": "missing" if gaps else "computed"}
