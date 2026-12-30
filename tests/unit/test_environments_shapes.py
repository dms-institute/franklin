"""One recipe, read four ways: NumPy, C for contact, JavaScript, and a room edit."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from franklin_environments.shapes import physics, room, scan

from physical_agent.hardware import implicit as sdf
from physical_agent.hardware import sdf_plugin

SHAPES = Path(room.__file__).parent
HOLE = [{"x": 0.12, "y": -0.05, "radius_m": 0.055}]


def plain(value):
    return json.loads(json.dumps(value))


def run_js(code: str, tmp_path: Path, data) -> object:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    (tmp_path / "in.json").write_text(json.dumps(data))
    script = tmp_path / "t.mjs"
    script.write_text(
        "import fs from 'node:fs';\n"
        f"const shapes = await import({(SHAPES / 'shapes.js').as_uri()!r});\n"
        f"const world = await import({(SHAPES / 'world.js').as_uri()!r});\n"
        f"const data = JSON.parse(fs.readFileSync({str(tmp_path / 'in.json')!r}, 'utf8'));\n"
        f"{code}\n"
    )
    done = subprocess.run([node, str(script)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_an_even_repeat_has_exactly_the_copies_asked_for():
    row = sdf.repeat(sdf.sphere(0.1), (1.0, 0, 0), (4, 1, 1))
    centres = [-1.5, -0.5, 0.5, 1.5]
    assert np.allclose(row.evaluate(np.array([[x, 0, 0] for x in centres])), -0.1)
    assert np.allclose(row.evaluate(np.array([[0.0, 0, 0], [2.5, 0, 0]])), [0.4, 0.9])
    odd = sdf.repeat(sdf.sphere(0.1), (1.0, 0, 0), (3, 1, 1))
    assert np.allclose(odd.evaluate(np.array([[-1.0, 0, 0], [0, 0, 0], [1, 0, 0]])), -0.1)


def test_waves_move_the_surface_by_their_height():
    field = sdf.waves(sdf.box((1, 1, 0.2)), [(0.01, 20.0, 0, 0, 0)])
    crest, dip = math.pi / 40, -math.pi / 40
    assert np.allclose(field.evaluate(np.array([[crest, 0, 0.11], [dip, 0, 0.09]])), 0, atol=1e-12)


def test_a_ray_lands_on_a_wavy_surface_and_not_past_it():
    field = sdf.waves(sdf.box((1, 1, 0.1)), [(0.01, 300.0, 0, 0, 0)])
    assert sdf.slope_bound(field.recipe) == pytest.approx(4.0)
    hit = sdf.ray_march(field, (-0.4, 0, 0.3), (1.0, 0, -0.5), maximum_m=2.0, steps=4000)
    assert hit["hit"]
    end = np.array([-0.4, 0, 0.3]) + hit["distance_m"] * np.array([1.0, 0, -0.5]) / math.hypot(
        1, 0.5
    )
    fine = np.linspace(0, hit["distance_m"] - 1e-4, 20000)
    before = np.array([-0.4, 0, 0.3]) + fine[:, None] * np.array([1.0, 0, -0.5]) / math.hypot(
        1, 0.5
    )
    assert abs(field.evaluate(end[None])[0]) < 1e-3
    assert field.evaluate(before).min() > 0


def test_only_relief_too_fine_to_feel_is_left_out_and_it_is_reported():
    fine, coarse = [0.0005, 2 * math.pi / 0.003, 0, 0, 0], [0.004, 2 * math.pi / 0.2, 0, 0, 0]
    out, dropped = sdf.smoothed(
        sdf.waves(sdf.box((1, 1, 1)), [fine, coarse]).recipe, shortest_m=0.02, tallest_m=0.0021
    )
    assert out["terms"] == [coarse]
    assert dropped == [{"height_m": 0.0005, "length_m": pytest.approx(0.003)}]


@pytest.mark.parametrize(
    "field",
    [
        sdf.repeat(sdf.sphere(0.02), (0.1, 0.1, 0), (4, 3, 1)),
        sdf.polar(sdf.translate(sdf.box((0.05, 0.02, 0.02)), (0.1, 0, 0)), 7),
        sdf.waves(sdf.box((0.2, 0.2, 0.05)), [(0.004, 40, 10, 0, 0.3)]),
        sdf.warp(sdf.box((0.2, 0.01, 0.2)), [(0, 0.02, 0, 40, 0, 0, 0.1)]),
        sdf.taper(sdf.cylinder(0.04, 0.2), "z", 1.0, 0.5),
        sdf.loft([(0, 0, 0), (0, 0, 0.1), (0.05, 0, 0.2)], [0.02, 0.03, 0.01], 0.01),
    ],
    ids=lambda f: f.recipe["op"],
)
def test_compiled_contact_code_matches_the_recipe(field, tmp_path):
    made = sdf_plugin.build(
        field, name="franklin.t" + field.recipe["op"].replace("_", ""), directory=tmp_path
    )
    if not made["ok"] and "compiler" in made["detail"]:
        pytest.skip(made["detail"])
    assert made["ok"], made
    assert sdf_plugin.verify(field, Path(made["library"]), samples=400)["ok"]


def test_the_page_reads_every_recipe_in_the_room_as_python_does(tmp_path):
    rng = np.random.default_rng(3)
    cases, wanted = [], []
    for thing in plain(room.build(HOLE))["objects"]:
        for part in thing["parts"]:
            field = sdf.from_recipe(part["recipe"])
            low, high = np.array(field.lower), np.array(field.upper)
            at = low - 0.02 + (high - low + 0.04) * rng.random((40, 3))
            cases.append({"recipe": part["recipe"], "at": at.tolist()})
            wanted.append(field.evaluate(at))
    got = run_js(
        "console.log(JSON.stringify(data.map(c => { const f = shapes.toFunction(c.recipe);"
        " return c.at.map(p => f(...p, 0)); })));",
        tmp_path,
        cases,
    )
    assert len(cases) > 30
    assert max(np.abs(np.array(a) - b).max() for a, b in zip(got, wanted, strict=True)) < 1e-9


def test_a_hole_cut_in_the_page_is_the_same_edit_as_in_python(tmp_path):
    whole = plain(room.build())
    got = run_js(
        "console.log(JSON.stringify(world.withHoles(data.room, data.holes)));",
        tmp_path,
        {"room": whole, "holes": HOLE},
    )
    assert got == plain(room.build(HOLE))


def test_the_page_and_the_robot_feel_the_same_shape(tmp_path):
    recipes = [p["recipe"] for o in plain(room.build())["objects"] for p in o["parts"]]
    got = run_js("console.log(JSON.stringify(data.map(world.feel)));", tmp_path, recipes)
    rng = np.random.default_rng(4)
    for js, recipe in zip(got, recipes, strict=True):
        mine = sdf.from_recipe(physics.feel(recipe))
        at = np.array(mine.lower) + (np.array(mine.upper) - np.array(mine.lower)) * rng.random(
            (50, 3)
        )
        assert np.allclose(sdf.from_recipe(js).evaluate(at), mine.evaluate(at), atol=1e-12)


def test_the_ball_falls_through_the_hole_and_only_then(tmp_path):
    pytest.importorskip("mujoco")
    if shutil.which("cc") is None:
        pytest.skip("no C compiler")
    from franklin_environments.shapes import chore

    spot = (HOLE[0]["x"], HOLE[0]["y"])
    assert not chore.through_the_table(tmp_path, [], spot, seconds=1.5)["went_through"]
    assert chore.through_the_table(tmp_path, HOLE, spot, seconds=1.5)["went_through"]


def test_waves_fitted_to_a_scan_bring_the_error_down():
    pytest.importorskip("scipy")
    pytest.importorskip("mujoco")
    n = 24
    u, v = np.meshgrid(
        np.linspace(0, 2 * np.pi, n, endpoint=False), np.linspace(0.02, np.pi - 0.02, n)
    )
    r = 0.05 * (1 + 0.06 * np.sin(3 * u) * np.sin(v) ** 3)
    points = np.stack(
        [r * np.sin(v) * np.cos(u), r * np.sin(v) * np.sin(u), r * np.cos(v)], -1
    ).reshape(-1, 3)
    faces = [
        t
        for i in range(n - 1)
        for j in range(n)
        for a, b, c, d in [
            (i * n + j, i * n + (j + 1) % n, (i + 1) * n + j, (i + 1) * n + (j + 1) % n)
        ]
        for t in ((a, c, b), (b, c, d))
    ]
    out = scan.compare(
        points, np.array(faces), seed=5, counts=(0, 12), fitted_on=800, tested_on=800
    )
    assert out["rows"][1]["waves"]["mean_m"] < 0.6 * out["rows"][0]["base only"]["mean_m"]
    assert len(out["recipes"][12]["terms"]) == 12


def test_a_strength_mesh_can_be_made_straight_from_a_recipe():
    from physical_agent.hardware.fea_solid import voxel_mesh

    slab = sdf.box((0.2, 0.1, 0.02))
    whole = voxel_mesh(slab, voxel_m=0.005)[2]
    assert whole.element_count == 40 * 20 * 4 * 6
    assert abs(whole.volume_error_fraction) < 0.01
    cut = voxel_mesh(sdf.difference(slab, sdf.cylinder(0.03, 0.1)), voxel_m=0.0025)[2]
    assert cut.mesh_volume_m3 == pytest.approx((0.02 - math.pi * 0.03**2) * 0.02, rel=0.02)


def test_an_already_convex_shape_stays_one_piece():
    pytest.importorskip("skimage")
    pytest.importorskip("scipy")
    from franklin_environments.shapes import triangles

    recipe = sdf.sphere(0.03).recipe
    pieces, _, _ = triangles.convex(recipe, 0.02, seed=1)
    assert len(pieces) == 1
    assert triangles.off_by(recipe, pieces, np.random.default_rng(1))["worst_m"] < 1e-4


def test_a_small_hole_is_never_taken_for_a_convex_shape(monkeypatch):
    pytest.importorskip("skimage")
    pytest.importorskip("scipy")
    from franklin_environments.shapes import triangles

    asked = []

    def cut(*args, **kwargs):
        asked.append(1)
        return subprocess.CompletedProcess(args, 1, "", "stopped here")

    monkeypatch.setattr(triangles.subprocess, "run", cut)
    top = sdf.difference(sdf.box((1.3, 0.78, 0.032)), sdf.cylinder(0.028, 0.2))
    with pytest.raises(RuntimeError, match="stopped here"):
        triangles.convex(top.recipe, 0.02, seed=1)
    assert asked
