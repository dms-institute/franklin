"""Equation-defined shapes as contact shapes: exact, fast, and usable anywhere."""

from __future__ import annotations

import ctypes
import json
import math
import shutil

import numpy as np
import pytest

from physical_agent.hardware import implicit, shape_contact
from physical_agent.hardware.assembly import Assembly, Instance
from physical_agent.hardware.catalogue import CatalogPart
from physical_agent.hardware.solids import Transform
from physical_agent.hardware.world import Prop, World, WorldGeom, build_model, generate_world

mujoco = pytest.importorskip("mujoco")
pytestmark = pytest.mark.skipif(not (shutil.which("c++") or shutil.which("g++")),
                                reason="needs a C++ compiler")

RING = {"op": "torus", "major_m": 0.05, "minor_m": 0.01, "centre": [0, 0, 0]}
CUP = {"op": "smooth_difference", "blend_m": 0.004,
       "of": [{"op": "cylinder", "radius_m": 0.04, "height_m": 0.09, "centre": [0, 0, 0]},
              {"op": "cylinder", "radius_m": 0.034, "height_m": 0.09, "centre": [0, 0, 0.01]}]}


@pytest.fixture(scope="module", autouse=True)
def folder(tmp_path_factory):
    place = tmp_path_factory.mktemp("shapes")
    before, shape_contact.CACHE = shape_contact.CACHE, place
    yield place
    shape_contact.use(True)
    shape_contact.CACHE = before


def _run(model, seconds):
    data = mujoco.MjData(model)
    for _ in range(round(seconds / model.opt.timestep)):
        mujoco.mj_step(model, data)
    return data


@pytest.mark.parametrize("recipe", [
    RING, CUP,
    {"op": "waves", "of": {"op": "rotate", "axis": "x", "angle_rad": 0.4, "of": RING},
     "terms": [[0.0006, 90.0, 30.0, 200.0, 0.3], [0.0004, -160.0, 80.0, 10.0, 1.0]]},
])
def test_compiled_slope_is_the_equations_own(recipe, folder):
    recipe = implicit.from_recipe(recipe).recipe
    name = shape_contact.compiled(recipe, folder)
    library = ctypes.CDLL(str(shape_contact._LOADED[name]))
    slope = getattr(library, f"franklin_{name.replace('.', '_')}_slope")
    slope.restype = ctypes.c_double
    field = implicit.from_recipe(recipe)
    points = np.random.default_rng(3).uniform(field.lower, field.upper, (400, 3))
    ours = np.zeros((400, 3))
    for i, p in enumerate(points):
        out = (ctypes.c_double * 3)()
        slope((ctypes.c_double * 3)(*p), out)
        ours[i] = out
    h = 1e-6
    theirs = np.stack([(field.evaluate(points + h * d) - field.evaluate(points - h * d)) / (2 * h)
                       for d in np.eye(3)], 1)
    assert np.abs(ours - theirs).max() < 1e-4


@pytest.mark.parametrize("recipe", [
    {"op": "sphere", "radius_m": 0.03, "centre": [0.01, 0.02, -0.03]},
    {"op": "capsule", "start": [0.01, 0, 0.02], "end": [0.05, 0.03, -0.04], "radius_m": 0.012},
    {"op": "cylinder", "radius_m": 0.02, "height_m": 0.08, "centre": [0.01, 0, 0], "axis": "x"},
    {"op": "cylinder", "radius_m": 0.02, "height_m": 0.08, "centre": [0, 0.01, 0], "axis": "y"},
    {"op": "box", "size_m": [0.02, 0.05, 0.09], "centre": [0.01, 0.02, 0.03]},
])
def test_simple_shapes_become_the_simulators_own_in_the_same_place(recipe):
    turned = {"op": "translate", "delta": [0.1, -0.2, 0.05],
              "of": {"op": "rotate", "axis": "y", "angle_rad": 0.7,
                     "of": {"op": "rotate", "axis": "z", "angle_rad": -0.4, "of": recipe}}}
    turned = implicit.from_recipe(turned).recipe
    native = shape_contact.simple(turned)
    assert native is not None and native["error_m"] == 0.0
    x, y = np.reshape(native["xyaxes"], (2, 3))
    frame = np.stack([x, y, np.cross(x, y)], 1)
    kind, size = native["type"], native["size"]
    way = np.random.default_rng(5).normal(size=(500, 3))
    way /= np.linalg.norm(way, axis=1, keepdims=True)
    if kind == "sphere":
        on = way * size[0]
    elif kind == "box":
        on = way / np.max(np.abs(way) / size, axis=1, keepdims=True)
    elif kind == "capsule":
        on = way * size[0] + np.outer(np.sign(way[:, 2]), [0, 0, size[1]])
    else:
        side = np.maximum(np.hypot(way[:, 0], way[:, 1]) / size[0], np.abs(way[:, 2]) / size[1])
        on = way / side[:, None]
    value = implicit.from_recipe(turned).evaluate(on @ frame.T + native["pos"])
    assert np.abs(value).max() < 1e-9


def test_depth_and_direction_match_the_exact_distance():
    """A ball against a ring has a known answer everywhere."""

    ball = 0.012
    shapes = shape_contact.Shapes()
    ring = shapes.geom(implicit.from_recipe(RING).recipe)
    model = mujoco.MjModel.from_xml_string(
        f'<mujoco>{shapes.blocks()}<worldbody>{ring}<body name="b"><freejoint/>'
        f'<geom type="sphere" size="{ball}"/></body></worldbody></mujoco>')
    data = mujoco.MjData(model)
    rng = np.random.default_rng(8)
    met = 0
    for _ in range(300):
        round_, across = rng.uniform(0, 2 * np.pi, 2)
        depth = rng.uniform(-0.002, 0.003)  # above zero: overlapping
        out = np.array([math.cos(round_), math.sin(round_), 0.0])
        way = math.cos(across) * out + math.sin(across) * np.array([0, 0, 1.0])
        data.qpos[:3] = 0.05 * out + way * (0.01 + ball - depth)
        data.qpos[3:] = [1, 0, 0, 0]
        mujoco.mj_forward(model, data)
        if depth < -1e-5:
            assert data.ncon == 0 or data.contact.dist.min() > 0
        elif depth > 1e-5:
            met += 1
            best = int(np.argmin(data.contact.dist))
            assert data.contact.dist[best] == pytest.approx(-depth, abs=2e-5)
            assert abs(np.dot(data.contact.frame[best][:3], way)) > 0.999
    assert met > 100


def test_a_world_from_recipes_settles_where_it_should():
    ring = implicit.from_recipe(RING).recipe
    xml, routes = shape_contact.world([
        {"name": "ring", "recipe": ring, "at": [0, 0, 0.02], "density": 800.0},
        {"name": "ball", "recipe": {"op": "sphere", "radius_m": 0.02, "centre": [0, 0, 0]},
         "at": [0.3, 0, 0.03], "density": 800.0}])
    assert [r["route"] for r in routes] == ["equation", "sphere"]
    data = _run(mujoco.MjModel.from_xml_string(xml), 1.0)
    assert data.body("ring").xpos[2] == pytest.approx(0.01, abs=6e-4)
    # The simulator's contact is a little soft, for its own ball as much as for ours.
    assert data.body("ball").xpos[2] == pytest.approx(0.02, abs=6e-4)
    assert np.abs(data.qvel).max() < 0.02


def test_handing_contact_back_to_the_simulator_still_works():
    xml, _ = shape_contact.world([
        {"name": "ring", "recipe": implicit.from_recipe(RING).recipe, "at": [0, 0, 0.012],
         "density": 800.0}])
    model = mujoco.MjModel.from_xml_string(xml)
    try:
        shape_contact.use(False)
        # Its search tries random places, so it lets the ring sink millimetres.
        assert 0.003 < _run(model, 0.5).body("ring").xpos[2] < 0.012
    finally:
        shape_contact.use(True)


def _world(**more):
    cup = implicit.from_recipe(CUP).recipe
    return World(name="table things", geoms=[
        WorldGeom(name="ground", shape="plane", size_m=(4, 4, 0.1)),
        WorldGeom(name="cup", shape="equation", recipe=cup, position_m=(0.5, 0.0, 0.045)),
    ], props=[Prop(mass_kg=0.02, geom=WorldGeom(
        name="ball", shape="sphere", size_m=(0.015,), position_m=(0.5, 0.0, 0.15)))], **more)


def _part(recipe):
    solid = implicit.solid(implicit.from_recipe(recipe), resolution_m=0.004)
    return Assembly(id="thing", name="thing", instances=[Instance(
        instance_id="ring", world_transform=Transform(position_m=(0.0, 0.0, 0.06)),
        part=CatalogPart(id="ring", name="ring", category="structure", mass_kg=0.1,
                         standard="none", material="pa12_sls",
                         solids=[solid]))])


def test_a_franklin_world_can_hold_a_hollow_cup():
    world = _world()
    model = build_model(_part(RING), world)
    data = _run(model, 1.5)
    # On the cup's inside floor (10 mm up), not on a lid across its mouth.
    assert data.body("ball").xpos[2] == pytest.approx(0.025, abs=1e-3)
    assert np.hypot(*(data.body("ball").xpos[:2] - [0.5, 0])) < 0.034
    assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "cup") >= 0


def test_a_robot_part_can_touch_as_its_equation_instead_of_a_box():
    """A ring over a post: the box around the ring sits on top, the ring goes down."""

    post = World(name="post", geoms=[
        WorldGeom(name="ground", shape="plane", size_m=(4, 4, 0.1)),
        WorldGeom(name="post", shape="cylinder", size_m=(0.03, 0.04), position_m=(0, 0, 0.04))])
    boxed = _run(build_model(_part(RING), post), 1.5)
    true = _run(build_model(_part(RING), post, true_shapes=True), 1.5)
    assert boxed.body("ring").xpos[2] > 0.08
    assert true.body("ring").xpos[2] < 0.03


def test_worlds_without_equations_are_saved_as_before():
    world = generate_world("rubble", seed=3)
    assert "recipe" not in json.dumps(world.model_dump(mode="json"))
    kept = _world()
    assert World.model_validate(kept.model_dump(mode="json")).digest == kept.digest
    with pytest.raises(ValueError):
        WorldGeom(name="x", shape="equation")


def test_a_pile_of_thin_and_wavy_things_stays_in_its_bin(tmp_path):
    """Thin walls hit fast once threw things out at thousands of metres a second."""

    cup = {"op": "difference", "of": [
        {"op": "cylinder", "radius_m": 0.035, "height_m": 0.09, "centre": [0, 0, 0.045]},
        {"op": "cylinder", "radius_m": 0.032, "height_m": 0.09, "centre": [0, 0, 0.049]}]}
    kinds = [cup, {"op": "torus", "major_m": 0.035, "minor_m": 0.008, "centre": [0, 0, 0]},
             {"op": "sphere", "radius_m": 0.025, "centre": [0, 0, 0]}]
    things = [{"name": f"wall{i}", "recipe": {"op": "box", "size_m": size, "centre": centre}}
              for i, (size, centre) in enumerate([([.02, .3, .4], [.14, 0, .2]), ([.02, .3, .4], [-.14, 0, .2]),
                                                  ([.3, .02, .4], [0, .14, .2]), ([.3, .02, .4], [0, -.14, .2])])]
    turn = np.random.default_rng(1).normal(size=(12, 4))
    for i in range(12):
        things.append({"name": f"thing{i}", "recipe": kinds[i % 3], "density": 600.0, "quat": turn[i].tolist(),
                       "at": [(i % 2 - .5) * .12, (i // 2 % 2 - .5) * .12, .08 + .1 * (i // 4)]})
    model = mujoco.MjModel.from_xml_string(shape_contact.world(things, tmp_path)[0])
    data = mujoco.MjData(model)
    fastest = 0.0
    for _ in range(1000):
        mujoco.mj_step(model, data)
        fastest = max(fastest, float(np.abs(data.qvel.reshape(-1, 6)[:, :3]).max()))
    assert fastest < 5.0
    assert (np.abs(data.xpos[5:, :2]) < 0.14).all() and (data.xpos[5:, 2] > -0.01).all()
    assert data.contact.dist.min() > -0.003
