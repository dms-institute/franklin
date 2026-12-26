# SPDX-License-Identifier: Apache-2.0
"""What stops when a part stops, what a set of faults has in common, and what is due."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from .place import Part, Place


def _parts(place: Place) -> dict[str, Part]:
    return {part.id: part for part in place.parts}


def fed_from(place: Place) -> dict[str, list[str]]:
    """Each part, with the parts it feeds directly."""
    feeds: dict[str, list[str]] = {part.id: [] for part in place.parts}
    for part in place.parts:
        for feed in part.fed_by:
            feeds[feed].append(part.id)
    return feeds


def downstream(place: Place, part_id: str) -> list[str]:
    """Everything that needs this part, nearest first."""
    feeds, found, line = fed_from(place), [], [part_id]
    if part_id not in feeds:
        raise ValueError(f"unknown part {part_id!r}")
    while line:
        for child in feeds[line.pop(0)]:
            if child not in found:
                found.append(child)
                line.append(child)
    return found


def upstream(place: Place, part_id: str) -> list[str]:
    """Everything this part needs, nearest first."""
    parts, found, line = _parts(place), [], [part_id]
    if part_id not in parts:
        raise ValueError(f"unknown part {part_id!r}")
    while line:
        for feed in parts[line.pop(0)].fed_by:
            if feed not in found:
                found.append(feed)
                line.append(feed)
    return found


def stopped(place: Place) -> dict[str, str]:
    """Parts that cannot work now, each with the part that stops it.

    A part needs everything it is fed by, so one stopped feed is enough.
    """
    causes: dict[str, str] = {}
    for part in place.parts:
        if part.state != "ok":
            causes[part.id] = part.id
    for part in place.parts:
        if part.state != "ok":
            for child in downstream(place, part.id):
                causes.setdefault(child, part.id)
    return causes


def find_cause(place: Place, failed: Iterable[str], working: Iterable[str] = ()) -> dict[str, Any]:
    """Which single part explains every failure. Anything a working part needs is cleared."""
    failed, working = list(dict.fromkeys(failed)), list(dict.fromkeys(working))
    if not failed:
        raise ValueError("name at least one part that does not work")
    if both := sorted(set(failed) & set(working)):
        raise ValueError(f"named as both working and not: {', '.join(both)}")
    cleared = set(working)
    for part_id in working:
        cleared.update(upstream(place, part_id))
    chains = [[part_id, *upstream(place, part_id)] for part_id in failed]
    shared = [one for one in chains[0] if all(one in chain for chain in chains)]
    suspects = [one for one in shared if one not in cleared]
    parts = _parts(place)
    # The most telling thing to look at next: something else each suspect feeds.
    checks = []
    for suspect in suspects:
        for child in downstream(place, suspect):
            if (parts[child].state == "ok" and child not in failed and child not in cleared
                    and child not in suspects):
                checks.append({"part": child, "tells": suspect})
                break
    return {
        "schema": "franklin.environments.cause.v1",
        "evidence": "computed",
        "physical_validation": False,
        "suspects": suspects,
        "cleared": sorted(cleared),
        "check_next": checks,
        "note": "" if suspects else (
            "No single part explains all of these. Look for more than one fault, or a link that "
            "is not in the file."),
    }


def due(place: Place, today: date) -> list[dict[str, Any]]:
    """Service dates, soonest first. A part with an interval and no date is missing, not fine."""
    rows = []
    for part in place.parts:
        if part.every_days is None:
            continue
        if part.serviced is None:
            rows.append({"part": part.id, "evidence": "missing", "due": None, "days": None})
            continue
        when = part.serviced + timedelta(days=part.every_days)
        rows.append({"part": part.id, "evidence": "computed", "due": when.isoformat(),
                     "days": (when - today).days})
    return sorted(rows, key=lambda row: (row["days"] is not None, row["days"] or 0))
