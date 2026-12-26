# SPDX-License-Identifier: Apache-2.0
"""Everything known about a place at one moment, in one hashed record."""

from __future__ import annotations

from datetime import date
from typing import Any

from physical_agent.core.primitives import content_hash
from physical_agent.harness_gate import orientation_stamp

from . import flows, physics, systems
from .place import Place


def report(place: Place, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    made = place.as_dict()
    circuits = physics.circuits(place)
    air = physics.airflow(place, today)
    water, heat = flows.water(place), flows.heat(place)
    due = systems.due(place, today)
    missing = [name for row in circuits for name in row["missing"]]
    missing += [name for row in circuits for run in row["runs"] for name in run["missing"]]
    # Rules that nobody has read yet are not a gap in the file.
    missing += [name for row in air if row["verdict"] != "rules" for name in row["missing"]]
    missing += [f"{row['part']}.serviced" for row in due if row["evidence"] == "missing"]
    missing += [name for row in water for name in row["missing"]]
    missing += heat["missing"] if heat else []
    fed = {part.id for part in place.parts if part.fed_by}
    roots = {"supply", "panel", "main", "gas", "furnace", "airhandler", "battery"}
    missing += [f"{part.id}.fed_by" for part in place.parts
                if part.id not in fed and part.kind not in roots]
    result = {
        "schema": "franklin.environments.report.v1",
        "place": place.name, "place_sha256": content_hash(made), "on": today.isoformat(),
        "source": place.source, "physical_validation": False,
        "stopped": systems.stopped(place),
        "feeds": {part.id: systems.downstream(place, part.id) for part in place.parts},
        "needs": {part.id: systems.upstream(place, part.id) for part in place.parts},
        "circuits": circuits, "air": air, "water": water, "heat": heat, "due": due,
        "missing": sorted(set(missing)),
        "limits": [
            "Loads, ratings, cables, fans and filters are what the place file declares. "
            "Nothing was measured here.",
            "Cable loss treats every load as resistive with copper at 20 degrees C.",
            "Water is at 15 degrees C. A pressure leaves out what a heater or filter itself takes, "
            "and counts all water as coming one way where hot and cold meet.",
            "Heat loss is for steady cold, without sun, people or machines, and treats rooms "
            "that are not heated as being as cold as outside.",
            "This is not an electrical inspection and does not replace an electrician.",
        ],
        "harness": orientation_stamp(),
    }
    result["report_sha256"] = content_hash(result)
    return result
