# SPDX-License-Identifier: Apache-2.0
"""Franklin Environments: water pressure, heat loss and sensor readings."""

from __future__ import annotations

import json
import math
import sys
import threading
import urllib.error
import urllib.request
from copy import deepcopy
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("scipy")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "environments"))

from franklin_environments import flows, report  # noqa: E402
from franklin_environments.cli import examples  # noqa: E402
from franklin_environments.place import load, parse  # noqa: E402
from franklin_environments.readings import Readings  # noqa: E402
from franklin_environments.server import make  # noqa: E402

PIPE = {"length_m": 20, "bore_mm": 13, "roughness_mm": 0.0015, "fittings_k": 8}
FLAT = {
    "schema": "franklin.environments.place.v1", "name": "Flat", "source": "Test", "ceiling_m": 2.5,
    "rooms": [{"id": "a", "name": "A", "box": [0, 0, 4, 5]},
              {"id": "b", "name": "B", "box": [4, 0, 4, 5]}],
    "openings": [{"axis": "x", "c": 0, "a": 1, "b": 3, "y0": 1, "y1": 2, "kind": "window",
                  "state": "closed"},
                 {"id": "ab", "axis": "x", "c": 4, "a": 1, "b": 2, "y0": 0, "y1": 2,
                  "kind": "need", "state": "open"}],
    "shell": {"wall_u": 0.3, "window_u": 1.2, "roof_u": 0.2, "floor_u": 0.25,
              "air_changes_h": 0.5, "inside_c": 20, "outside_c": -5, "ground_c": 8},
    "parts": [
        {"id": "main", "name": "Main", "kind": "main", "room": "a", "at": [1, 1],
         "pressure_kpa": 300, "height_m": 0},
        {"id": "shower", "name": "Shower", "kind": "shower", "room": "b", "at": [1, 1],
         "fed_by": ["main"], "height_m": 2, "flow_l_min": 9, "needs_kpa": 100, "pipe": PIPE}],
    "sensors": [
        {"id": "warm", "name": "Bedroom", "measures": "temperature_c", "room": "a", "low": 16,
         "every_s": 60},
        {"id": "leak", "name": "Leak", "measures": "leak", "room": "b", "part": "shower"},
        {"id": "door", "name": "Door", "measures": "door", "room": "a", "opening": "ab"}]}


def flat(**changes):
    return parse(deepcopy(FLAT) | changes)


def test_the_pressure_at_a_shower_is_what_the_formulas_give_by_hand():
    (row,) = flows.water(flat())
    speed = 9 / 60000 / (math.pi * 0.0065**2)
    reynolds = 999.1 * speed * 0.013 / 1.138e-3
    friction = (-1.8 * math.log10((0.0015 / 13 / 3.7) ** 1.11 + 6.9 / reynolds)) ** -2
    drop = (friction * 20 / 0.013 + 8) * 999.1 * speed**2 / 2 / 1000
    assert row["still_kpa"] == pytest.approx(300 - 999.1 * 9.80665 * 2 / 1000)
    assert row["kpa"] == pytest.approx(row["still_kpa"] - drop)
    assert (row["verdict"], row["evidence"]) == ("ok", "computed")


def test_a_shared_pipe_carries_the_water_of_everything_that_is_open():
    parts = deepcopy(FLAT["parts"])
    parts[1]["fed_by"] = ["pump"]
    parts += [{"id": "pump", "name": "Pump", "kind": "pump", "room": "a", "at": [1, 1],
               "fed_by": ["main"], "pipe": PIPE},
              {"id": "tap", "name": "Tap", "kind": "tap", "room": "b", "at": [1, 1],
               "fed_by": ["pump"], "height_m": 1, "flow_l_min": 12, "pipe": PIPE}]
    place = flat(parts=parts)
    alone = {row["outlet"]: row for row in flows.water(place)}
    both = {row["outlet"]: row for row in flows.water(place, ["tap"])}
    assert both["shower"]["kpa"] < alone["shower"]["kpa"] - 20
    assert both["shower"]["pipes"][1] == alone["shower"]["pipes"][1]  # Its own pipe is not shared.
    assert both["tap"] == alone["tap"]
    with pytest.raises(ValueError, match="not a water outlet"):
        flows.water(place, ["main"])


def test_too_little_pressure_is_said_and_never_a_negative_flow():
    parts = deepcopy(FLAT["parts"])
    parts[0]["pressure_kpa"] = 100
    assert flows.water(flat(parts=parts))[0]["verdict"] == "low"
    parts[0]["pressure_kpa"] = 30
    assert flows.water(flat(parts=parts))[0]["verdict"] == "short"


def test_missing_facts_about_water_and_walls_are_listed_and_not_filled_in():
    parts = deepcopy(FLAT["parts"])
    del parts[1]["flow_l_min"], parts[1]["pipe"], parts[0]["height_m"]
    made = report(flat(parts=parts, shell={"wall_u": 0.3, "inside_c": 20, "outside_c": 0}))
    assert made["water"][0]["kpa"] is None
    assert {"shower.pipe", "shower.flow_l_min", "main.height_m", "shell.roof_u",
            "shell.ground_c", "shell.air_changes_h"} <= set(made["missing"])
    assert made["heat"]["at_least"] and made["heat"]["watts"] > 0
    assert made["physical_validation"] is False


@pytest.mark.parametrize("name", ["house", "workshop"])
def test_a_file_that_says_nothing_about_pipes_or_walls_gets_no_complaint(name):
    made = report(load(examples()[name]))
    assert made["water"] == [] and made["heat"] is None
    assert not [one for one in made["missing"] if one.startswith("shell") or "pipe" in one]


def test_townhouse_has_pressure_at_six_outlets_and_a_heat_budget():
    made = report(load(examples()["townhouse"]))
    assert len(made["water"]) == 6
    assert all(row["evidence"] == "computed" and row["kpa"] > 0 for row in made["water"])
    heat = made["heat"]
    assert heat["watts"] > 0
    assert heat["watts"] == pytest.approx(sum(room["watts"] for room in heat["rooms"]))


def test_heat_loss_by_hand_for_two_rooms():
    made = flows.heat(flat())
    a, b = made["rooms"]
    assert a["areas_m2"]["window"] == pytest.approx(2, abs=0.05)
    assert a["areas_m2"]["wall"] == pytest.approx(13 * 2.5 - 2, abs=0.05)
    assert a["areas_m2"]["door"] == 0  # The door to the next warm room loses nothing.
    air = 1.204 * 1006 * 50 * 0.5 / 3600 * 25
    assert b["watts"] == pytest.approx(32.5 * 0.3 * 25 + 20 * 0.2 * 25 + 20 * 0.25 * 12 + air,
                                       rel=0.01)
    assert made["watts"] == pytest.approx(a["watts"] + b["watts"])


def test_a_warm_room_above_saves_the_roof_and_a_slanted_wall_has_its_own_length():
    rooms = [{"id": "a", "name": "A", "box": [0, 0, 4, 4],
              "outline": [[0, 0], [4, 0], [4, 1], [1, 4], [0, 4]]},
             {"id": "up", "name": "Up", "box": [0, 0, 2, 2], "level": 1}]
    made = flows.heat(parse(deepcopy(FLAT) | {
        "rooms": rooms, "levels": [{"level": 1, "name": "Upstairs", "y": 2.7}],
        "parts": [], "openings": [], "sensors": []}))
    below, above = (row["areas_m2"] for row in made["rooms"])
    assert below["wall"] == pytest.approx((4 + 1 + math.hypot(3, 3) + 1 + 4) * 2.5, rel=0.01)
    assert below["roof"] == pytest.approx(11.5 - 4, rel=0.02)
    assert below["floor"] == pytest.approx(11.5, rel=0.02)
    assert above["floor"] == 0 and above["roof"] == pytest.approx(4)


def test_a_reading_is_late_when_the_sensor_goes_quiet_and_never_before_the_first(tmp_path):
    path = tmp_path / "readings.json"
    readings = Readings(flat(), path)
    assert {row["state"] for row in readings.now()} == {"never"}
    readings.put([{"id": "warm", "value": 15.2, "time": 1000}, {"id": "leak", "value": True}],
                 now=1000)
    rows = {row["id"]: row for row in readings.now(1010)}
    assert rows["warm"]["state"] == "low" and rows["leak"]["state"] == "alarm"
    late = {row["id"]: row for row in readings.now(2000)}["warm"]
    assert (late["state"], late["last_state"], late["age_s"]) == ("late", "low", 1000)
    # An older reading that arrives afterwards fills the past and does not become the newest.
    assert readings.put([{"id": "warm", "value": 20, "time": 900}], now=1010) == []
    assert [one["value"] for one in readings.past_of("warm")] == [20, 15.2]
    readings.save()
    assert path.stat().st_mode & 0o077 == 0
    assert Readings(flat(), path).now(1010)[0]["value"] == 15.2


@pytest.mark.parametrize("bad", [
    {"id": "nobody", "value": 1}, {"id": "warm", "value": "hot"}, {"id": "warm", "value": True},
    {"id": "leak", "value": 1}, {"id": "door", "value": "shut"}, {"id": "warm"},
    {"id": "warm", "value": 1, "time": 1e12}])
def test_a_wrong_reading_is_refused_and_nothing_with_it_is_kept(bad):
    readings = Readings(flat())
    with pytest.raises(ValueError):
        readings.put([{"id": "warm", "value": 20}, bad])
    assert readings.now()[0]["state"] == "never"


def test_a_sensor_must_be_on_something_that_is_there():
    sensors = [FLAT["sensors"][0] | {"part": "gone"}]
    with pytest.raises(ValueError, match="unknown part"):
        flat(sensors=sensors)


def test_readings_over_http_reach_the_routes_and_stay_away_from_guests(tmp_path):
    def ask(server, path, body=None, **headers):
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_address[1]}{path}",
            None if body is None else json.dumps(body).encode(),
            {"Content-Type": "application/json", **headers})
        with urllib.request.urlopen(request, timeout=10) as answer:
            return json.load(answer)

    own, open_ = make(flat(), 0, memory=tmp_path), make(flat(), 0)
    open_.RequestHandlerClass.access.name("https://open.example", anyone=True)
    for server in (own, open_):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        sent = {"readings": [{"id": "door", "value": "closed"}, {"id": "warm", "value": 21}]}
        assert ask(own, "/api/readings", sent) == {"taken": 2, "new": 2}
        rows = {row["id"]: row for row in ask(own, "/api/readings")["readings"]}
        assert rows["warm"]["state"] == "ok" and rows["leak"]["state"] == "never"
        doors = {one["id"]: one for one in ask(own, "/api/memory/doors", {"now": None})["doors"]}
        assert (doors["ab"]["state"], doors["ab"]["source"]) == ("closed", "sensor door")
        for body in (None, sent):
            with pytest.raises(urllib.error.HTTPError) as refused:
                ask(open_, "/api/readings", body, Host="open.example")
            assert refused.value.code == 403
    finally:
        for server in (own, open_):
            server.shutdown()
            server.server_close()
