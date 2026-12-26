"""Franklin Environments: the place file, what feeds what, and the physics on Classical."""

from __future__ import annotations

import ast
import json
import shutil
import sys
import zipfile
from copy import deepcopy
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("scipy")
pytest.importorskip("mujoco")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "environments"))

from franklin_environments import load, report, save  # noqa: E402
from franklin_environments.cli import examples, main  # noqa: E402
from franklin_environments.place import parse  # noqa: E402
from franklin_environments.systems import (  # noqa: E402
    downstream,
    due,
    find_cause,
    stopped,
    upstream,
)

DAY = date(2026, 12, 25)


def flat(**changes) -> dict:
    return {
        "schema": "franklin.environments.place.v1", "name": "Flat", "source": "Test",
        "ceiling_m": 2.5,
        "rooms": [{"id": "kitchen", "name": "Kitchen", "use": "kitchen", "box": [0, 0, 4, 3]}],
        "parts": [
            {"id": "panel", "name": "Panel", "kind": "panel", "room": "kitchen", "at": [95, 50]},
            {"id": "b1", "name": "Breaker", "kind": "breaker", "room": "kitchen", "at": [95, 55],
             "fed_by": ["panel"], "volts": 120, "rating_a": 20},
            {"id": "kettle", "name": "Kettle", "kind": "outlet", "room": "kitchen",
             "at": [40, 5], "fed_by": ["b1"], "watts": 1500, "run_m": 9, "awg": 12},
        ],
    } | changes


def test_core_never_imports_environments():
    for path in (ROOT / "src" / "physical_agent").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "franklin_environments" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            names = [one.name for one in node.names] if isinstance(node, ast.Import) else (
                [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            assert not any(name.startswith("franklin_environments") for name in names), path


@pytest.mark.parametrize("name", sorted(examples()))
def test_examples_load_say_they_are_synthetic_and_round_trip(name, tmp_path):
    place = load(examples()[name])
    assert "synthetic" in place.source
    save(place, tmp_path / "place.json")
    assert load(tmp_path / "place.json") == place


def broken_places():
    def with_parts(edit):
        made = flat()
        edit(made["parts"])
        return made

    twice = flat()
    twice["rooms"].append({"id": "hall", "name": "Hall", "box": [3, 0, 4, 3]})
    return {
        "unknown feed": with_parts(lambda p: p[2].update(fed_by=["nothing"])),
        "unknown room": with_parts(lambda p: p[2].update(room="attic")),
        "unknown kind": with_parts(lambda p: p[2].update(kind="wizard")),
        "same id": with_parts(lambda p: p.append(deepcopy(p[2]))),
        "loop": with_parts(lambda p: p[0].update(fed_by=["kettle"])),
        "unknown key": flat(colour="red"),
        "overlap": twice,
        "other schema": flat(schema="franklin.environments.place.v9"),
        "endless": with_parts(lambda p: p[2].update(watts=float("inf"))),
    }


@pytest.mark.parametrize("name", sorted(broken_places()))
def test_a_wrong_file_is_refused(name):
    with pytest.raises(ValueError):
        parse(broken_places()[name])


def test_circuit_and_cable_match_hand_calculation():
    row, = report(parse(flat()), DAY)["circuits"]
    assert row["amps"] == pytest.approx(12.5)
    assert row["share"] == pytest.approx(0.625)
    assert row["verdict"] == "ok"
    # AWG 12 is 3.3088 mm2. Copper at 20 C: 1.68e-8 to 1.7241e-8 ohm m. 18 m there and back.
    drop = row["runs"][0]["drop_v"]
    assert 12.5 * 1.67e-8 * 18 / 3.309e-6 < drop < 12.5 * 1.725e-8 * 18 / 3.308e-6


def test_a_missing_load_is_missing_not_zero():
    made = flat()
    made["parts"].append({"id": "hob", "name": "Hob", "kind": "appliance", "room": "kitchen",
                          "at": [10, 5], "fed_by": ["b1"]})
    answer = report(parse(made), DAY)
    row, = answer["circuits"]
    assert row["evidence"] == row["verdict"] == "missing"
    assert "hob.watts" in answer["missing"]
    made["parts"][2]["watts"] = 3000  # Too much already, whatever the hob draws.
    assert report(parse(made), DAY)["circuits"][0]["verdict"] == "over"


def test_a_fault_stops_what_it_feeds():
    place = load(examples()["house"])
    assert "l-kitchen" in downstream(place, "b-lights")
    assert upstream(place, "l-kitchen")[0] == "b-lights"
    made = place.as_dict()
    next(one for one in made["parts"] if one["id"] == "b-lights")["state"] = "off"
    assert stopped(parse(made))["l-kitchen"] == "b-lights"


def test_one_cause_is_found_and_working_parts_clear_theirs():
    place = load(examples()["house"])
    answer = find_cause(place, ["l-kitchen", "l-living"], ["o-kitchen"])
    assert answer["suspects"] == ["b-lights"]
    assert "panel" in answer["cleared"]
    assert answer["check_next"][0]["part"] == "l-bath"  # The bedroom light is known to be out.
    assert not find_cause(place, ["l-kitchen", "o-kitchen"], ["l-bath", "a-fridge"])["suspects"]
    with pytest.raises(ValueError):
        find_cause(place, ["l-kitchen"], ["l-kitchen"])


def test_service_without_a_date_is_missing():
    made = flat()
    made["parts"][2] |= {"every_days": 30}
    assert due(parse(made), DAY)[0]["evidence"] == "missing"
    made["parts"][2] |= {"serviced": "2026-12-01"}
    assert due(parse(made), DAY)[0]["days"] == 6


def test_an_old_filter_moves_less_air_and_is_only_estimated():
    air, = report(load(examples()["house"]), DAY)["air"]
    assert air["clean"]["flow_m3_s"] > air["due"]["flow_m3_s"]
    assert air["now"]["evidence"] == "estimated"
    assert air["now"]["flow_m3_s"] < air["due"]["flow_m3_s"]  # It is past its date.


def test_airflow_waits_for_the_rules(monkeypatch):
    from franklin_environments import physics

    from physical_agent import harness_gate

    def refuse(*_args):
        raise harness_gate.HarnessNotAcknowledged("not read")

    monkeypatch.setattr(physics, "solve_airflow", refuse)
    answer = report(load(examples()["house"]), DAY)
    assert answer["air"][0]["verdict"] == "rules"
    assert answer["air"][0]["evidence"] == "missing"
    assert answer["circuits"][0]["evidence"] == "computed"


def test_the_record_is_hashed_repeatable_and_claims_no_validation():
    place = load(examples()["workshop"])
    first, again = report(place, DAY), report(place, DAY)
    assert first["report_sha256"] == again["report_sha256"]
    assert first["physical_validation"] is False
    assert {"boost.serviced", "charger.watts"} <= set(first["missing"])
    json.dumps(first)


def test_command_line(capsys):
    assert main(["check", "house", "--on", "2026-12-25"]) == 0
    assert "Bedroom light" in capsys.readouterr().out
    assert main(["check", "no-such-place.json"]) == 1


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_the_simulator_file_opens_in_mujoco(tmp_path):
    mujoco = pytest.importorskip("mujoco")
    from franklin_environments.export import simulator

    zipfile.ZipFile(BytesIO(simulator(load(examples()["house"])))).extractall(tmp_path)
    model = mujoco.MjModel.from_xml_path(str(next(tmp_path.rglob("home.xml"))))
    data = mujoco.MjData(model)
    mujoco.mj_step(model, data, 200)
    assert model.njnt > 5
    assert not any(one.number for one in data.warning)


def test_a_measured_room_shows_its_paint_and_a_lamp_when_it_has_no_window():
    from franklin_environments.drawing import drawing

    room = {"id": "kitchen", "name": "Kitchen", "use": "kitchen", "box": [0, 0, 4, 3],
            "paint": "#aebaae", "scanned": True}
    window = {"axis": "z", "c": 0, "a": 1, "b": 2, "y0": 0.9, "y1": 2, "kind": "window",
              "state": "closed"}
    base = {"schema": "franklin.environments.place.v1", "name": "Flat", "source": "Test",
            "ceiling_m": 2.5, "rooms": [room], "parts": []}
    (dark,) = drawing(parse(base))["rooms"]
    (lit,) = drawing(parse(base | {"openings": [window]}))["rooms"]
    assert dark["paint"] == "aebaae" and dark["lamp"] == "on"
    assert lit["lamp"] == ""
