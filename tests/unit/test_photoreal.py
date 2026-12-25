"""Every catalogue part can be photographed, and the picture agrees with the part."""

import math

import pytest

from physical_agent.hardware import catalogue, photoreal
from physical_agent.hardware.editor import EditSession, make_part
from physical_agent.hardware.printed import PRINTED_PARTS
from physical_agent.hardware.solids import Solid

PARTS = sorted(catalogue.CATALOGUE) + sorted(set(PRINTED_PARTS) - set(catalogue.CATALOGUE))
STEPS = {"lathe", "turn", "box", "ball", "prism", "hex", "thread", "wire", "coil", "skin", "ink", "text"}


def _part(name):
    return make_part(name, catalogue.SAMPLE_ARGUMENTS.get(name, {}))


def _points(step):
    """Corners that bound a step, in its own frame."""
    kind = step["o"]
    if kind in {"lathe", "turn"}:
        return [
            (s * r, t * r, z) for r, z in step["p"] for s, t in ((1, 0), (-1, 0), (0, 1), (0, -1))
        ]
    if kind == "box":
        return [
            tuple(c + s * h for c, h, s in zip(step["c"], step["h"], signs, strict=True))
            for signs in ((a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1))
        ]
    if kind == "ball":
        r = step["r"] if isinstance(step["r"], list) else [step["r"]] * 3
        return [
            tuple(c + s * r[k] * (i == k) for i, c in enumerate(step["c"]))
            for k in range(3)
            for s in (-1, 1)
        ]
    if kind == "prism":
        turns = [i / step["n"] * 2 * math.pi for i in range(step["n"])]
        return [
            (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a), z)
            for a in turns
            for x, y in step["p"]
            for z in step["z"]
        ]
    if kind in {"hex", "thread"}:
        r = step["af"] / math.sqrt(3) if kind == "hex" else max(f[1] for f in step["f"])
        return [(x, y, z) for z in step["z"] for x, y in ((r, 0), (-r, 0), (0, r), (0, -r))]
    if kind in {"ink", "text"}:
        # Print lies flat on a face, or wraps round a shaft of the given radius.
        flat = [p for line in step["l"] for p in line] if kind == "ink" else [(0, 0)]
        depth = step.get("bend", 0) or step.get("roll", 0)
        return [(x, y, depth) for x, y in flat] if not step.get("roll") else [(0, 0, depth)]
    if kind == "wire":
        return [tuple(p) for p in step["p"]]
    return [tuple(p) for ring in step["g"] for p in ring]


def _bounds(recipe):
    points = []
    for step in recipe["s"]:
        own = _points(step)
        for m in step.get("t", [[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]]):
            points += [
                [sum(m[i * 4 + j] * p[j] for j in range(3)) + m[i * 4 + 3] for i in range(3)]
                for p in own
            ]
    assert all(math.isfinite(v) for p in points for v in p)
    return [min(p[i] for p in points) for i in range(3)], [
        max(p[i] for p in points) for i in range(3)
    ]


@pytest.mark.parametrize("name", PARTS)
def test_every_part_has_a_detailed_recipe_of_its_own_size(name):
    part = _part(name)
    assert name in photoreal.RECIPES
    drawn = photoreal.Recipe(part)
    photoreal.RECIPES[name](drawn)  # Raises rather than falling back to the envelope.
    key, recipe = photoreal.look(part)
    assert key and recipe["s"]
    assert {step["o"] for step in recipe["s"]} <= STEPS
    assert all(0 <= step["m"] < len(recipe["m"]) for step in recipe["s"])
    low, high = _bounds(recipe)
    want_low, want_high = photoreal.bounds(part)
    size = max(b - a for a, b in zip(want_low, want_high, strict=True))
    # Never smaller than the part, but for a nut's flats. Leads and plugs may stick out.
    # Two printed parts are drawn from their description, because their envelopes are turned:
    # the clip's cable bore stands upright through its base, and the gusset's web lies
    # outside the corner.
    short = {"ball_screw_nut": 0.2, "cable_clip": 0.11, "corner_gusset": 0.17}.get(name, 0.06)
    for i in range(3):
        assert low[i] <= want_low[i] + max(1.0, short * size), (name, i, low[i], want_low[i])
        assert high[i] >= want_high[i] - max(1.0, short * size), (name, i, high[i], want_high[i])
        assert low[i] >= want_low[i] - max(3.0, size), (name, i)
        assert high[i] <= want_high[i] + max(3.0, size), (name, i)


def test_a_changed_part_never_gets_the_stock_picture():
    plate = _part("joining_plate")
    before = photoreal.look(plate)
    cut = plate.model_copy(deep=True)
    cut.solids.append(Solid(shape="cylinder", radius_m=0.001, height_m=0.1, operation="cut"))
    assert photoreal.look(cut) != before
    screw = _part("socket_head_screw")
    screw.parameters["mesh_source"] = "maker.stl"
    assert photoreal.look(screw) is None
    lofted = _part("washer")
    lofted.parameters["loft_recipe"] = {"sections": [1, 2]}
    assert photoreal.look(lofted) is None


def test_the_scene_carries_one_recipe_for_equal_parts():
    session = EditSession()
    for _ in range(3):
        session.add("socket_head_screw", {})
    for scene in (session.scene_manifest(), session.scene()):
        assert len(scene["looks"]) == 1
        for item in scene["instances"]:
            assert item["look"] in scene["looks"]
            assert len(item["matrix"]) == 12
            assert item["solids"]  # The engineering geometry is still there.


def test_a_recipe_does_not_change_the_part():
    part = _part("stepper_motor")
    before = part.model_dump_json()
    photoreal.look(part)
    assert part.model_dump_json() == before


@pytest.mark.parametrize("name", sorted(PRINTED_PARTS))
def test_printed_parts_made_in_code_look_like_the_editor_ones(name):
    made = PRINTED_PARTS[name]().part
    assert "builder" not in made.parameters
    found = photoreal.look(made)[1]
    if name in catalogue.CATALOGUE:  # The aluminium motor plate has the same name.
        assert any(m["color"] == photoreal.STUFF["print"][0] for m in found["m"])
    else:
        assert found == photoreal.look(make_part(name, {}))[1]


def test_print_says_only_what_the_catalogue_knows():
    pack = _part("battery_pack")
    words = [s["s"] for s in photoreal.look(pack)[1]["s"] if s["o"] == "text"]
    assert f"{photoreal.figure(pack.parameters['capacity_ah'] * 1000)} MAH" in words
    del pack.parameters["capacity_ah"]
    drawn = photoreal.Recipe(pack)
    photoreal.RECIPES["battery_pack"](drawn)
    assert not any("MAH" in s["s"] for s in drawn.steps if s["o"] == "text")


@pytest.mark.parametrize("name", ["controller_board", "motor_driver", "imu_module"])
def test_a_board_is_drawn_the_same_way_every_time(name):
    assert photoreal.look(_part(name)) == photoreal.look(_part(name))
