"""How early or late does each contact method notice a touch, and what does it cost?

One thing is slid toward another from a random side. A dense reference (every
0.4 mm of both surfaces, checked against both equations) says exactly where they
first meet; each method is asked the same, and the gap between the two answers is
its error in metres. Time is for one whole contact check in MuJoCo.

    python -m franklin_environments.shapes.touch_test OUT.json FOLDER [poses]
"""

# ruff: noqa: E501
from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from physical_agent.hardware import implicit, shape_contact

from . import physics, room, triangles

EARLY_M, LATE_M = 0.040, 0.010  # an error beyond these is recorded as these


def things() -> dict[str, dict[str, Any]]:
    rng = np.random.default_rng(11)

    def ripples(count: int, height: float, shortest: float) -> list[list[float]]:
        way = rng.normal(size=(count, 3))
        way /= np.linalg.norm(way, axis=1, keepdims=True)
        length = shortest * (1 + 2 * rng.random(count))
        return [
            [height * float(rng.random()), *(w * 2 * np.pi / s).tolist(), 6.28 * float(rng.random())]
            for w, s in zip(way, length, strict=True)
        ]

    by_name = {o["id"]: o for o in room.build()["objects"]}

    def whole(name: str) -> dict[str, Any]:
        parts = physics.parts_of(by_name[name])
        return parts[0] if len(parts) == 1 else {"op": "union", "of": parts}

    return {
        "mug": whole("mug"),
        "drawer": whole("drawer"),
        "fruit": {
            "op": "waves",
            "of": {"op": "sphere", "radius_m": 0.034, "centre": [0, 0, 0]},
            "terms": ripples(24, 0.0006, 0.02),
        },
        "cushion": {
            "op": "waves",
            "of": {"op": "rounded_box", "size_m": [0.36, 0.36, 0.12], "radius_m": 0.05, "centre": [0, 0, 0]},
            "terms": ripples(40, 0.0016, 0.05),
        },
    }


PAIRS = [("mug", "mug"), ("fruit", "mug"), ("mug", "drawer"), ("fruit", "cushion"), ("mug", "cushion")]


def surface_points(recipe: dict[str, Any]) -> np.ndarray:
    field = implicit.from_recipe(recipe)
    size = float(max(np.asarray(field.upper) - np.asarray(field.lower)))
    points, _ = triangles.surface(recipe, cells=min(int(size / 0.0004), 420), finest_m=0.0004)
    for _ in range(3):
        g = implicit.gradient(field, points)
        points = points - g * (field.evaluate(points) / np.maximum((g * g).sum(1), 1e-3))[:, None]
    return points[np.abs(field.evaluate(points)) < 1e-6]


def turn_of(q: np.ndarray) -> np.ndarray:
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def first_touch(a: Any, b: Any, turn: np.ndarray, start: np.ndarray, way: np.ndarray, far: float) -> float | None:
    """Distance A travels before it meets B: never steps farther than is safe."""

    sides = [(b[0], a[1] @ turn.T + start, 1.0, b[2]), (a[0], None, -1.0, a[2])]
    floors = [np.full(len(a[1]), -np.inf), np.full(len(b[1]), -np.inf)]
    gone = 0.0
    while gone < far:
        near = np.inf
        for i, (field, points, _, steep) in enumerate(sides):
            todo = floors[i]
            order = np.argpartition(todo, min(4000, len(todo) - 1))[:4000]
            for some in (order, None):
                which = np.flatnonzero(todo < near) if some is None else some
                if not len(which):
                    continue
                at = points[which] + gone * way if i == 0 else (b[1][which] - start - gone * way) @ turn
                value = field.evaluate(at) / steep
                todo[which] = value
                near = min(near, float(value.min()))
        if near < 3e-6:
            return gone
        gone += near
        for f in floors:
            f -= near
    return None


def markup(kind: str, name: str, recipe: dict[str, Any], folder: Path, setting: Any, seen: dict[str, Any]) -> tuple[str, str, str]:
    """Geoms, assets and extension for one thing under one method."""

    if kind in ("math", "search"):
        shapes = shape_contact.Shapes(folder / "lib", gap_m=setting if kind == "math" else None)
        text = shapes.geom(recipe)
        seen["points"] = sum(r.get("points", 0) for r in shapes.routes)
        return text, "".join(shapes.assets.values()), "".join(shapes.plugins.values())
    if kind == "octree":
        points, faces = triangles.surface(recipe, cells=setting)
        file = folder / f"{name}_{setting}.stl"
        triangles.write_stl(file, points, faces)
        seen["points"] = len(faces)
        return f'<geom type="sdf" mesh="{name}"/>', f'<mesh name="{name}" file="{file}"/>', ""
    parts = recipe["of"] if recipe["op"] == "union" else [recipe]
    pieces = []
    for i, part in enumerate(parts):
        store = folder / f"{name}_{i}_{setting}.npz"
        if not store.exists():
            if setting == "hull":
                made = [triangles.surface(part)]
            else:
                made = triangles.convex(part, setting, 7)[0]
            np.savez(store, **{f"{k}{j}": v for j, m in enumerate(made) for k, v in zip("pf", m, strict=True)})
        with np.load(store) as z:
            pieces += [(z[f"p{j}"], z[f"f{j}"]) for j in range(len(z.files) // 2)]
    text = assets = ""
    for j, (p, f) in enumerate(pieces):
        file = folder / f"{name}_{setting}_{j}.stl"
        triangles.write_stl(file, p, f)
        assets += f'<mesh name="{name}{j}" file="{file}"/>'
        text += f'<geom type="mesh" mesh="{name}{j}"/>'
    seen["points"] = len(pieces)
    return text, assets, ""


METHODS: list[tuple[str, str, Any]] = [
    *[("math", f"our equations, {g * 1e3:g} mm", g) for g in (0.002, 0.003, 0.005, 0.008, 0.012, 0.02)],
    *[("search", f"MuJoCo's search, {n}", n) for n in (10, 40)],
    ("pieces", "one hull per part", "hull"),
    *[("pieces", f"triangle pieces, {t}", t) for t in (0.2, 0.1, 0.05, 0.02)],
    *[("octree", f"triangles in an octree, {c}", c) for c in (60, 110)],
]


def run(out: Path, folder: Path, poses: int) -> None:
    import mujoco

    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    made = things()
    dense = {n: (implicit.from_recipe(r), surface_points(r), implicit.slope_bound(r)) for n, r in made.items()}
    rows: list[dict[str, Any]] = []
    for ia, (one, two) in enumerate(PAIRS):
        rng = np.random.default_rng(100 + ia)
        a, b = dense[one], dense[two]
        mid = (np.asarray(b[0].lower) + b[0].upper) / 2
        half = (np.asarray(b[0].upper) - b[0].lower) / 2
        own = (np.asarray(a[0].lower) + a[0].upper) / 2
        trials = []
        while len(trials) < poses:
            q = rng.normal(size=4)
            q /= np.linalg.norm(q)
            way = rng.normal(size=3)
            way /= np.linalg.norm(way)
            far = 0.05 + float(np.linalg.norm(half) + np.linalg.norm(np.asarray(a[0].upper) - a[0].lower) / 2)
            aim = mid + half * rng.uniform(-0.8, 0.8, 3)
            start = aim - way * 2 * far - turn_of(q) @ own
            touch = first_touch(a, b, turn_of(q), start, way, 3 * far)
            if touch is not None:
                trials.append((q, way, start, touch))
        print(one, two, "reference done", flush=True)
        for kind, label, setting in METHODS:
            try:
                clock = time.perf_counter()
                seen: dict[str, Any] = {}
                left = markup(kind, one, made[one], folder, setting, seen)
                points = seen["points"]
                right = markup(kind, two, made[two], folder, setting, seen) if two != one else left
                points += seen["points"]
                extra = f'sdf_iterations="10" sdf_initpoints="{setting if kind == "search" else 40}"'
                both = dict.fromkeys([left[1], right[1]])
                plugins = "".join(dict.fromkeys([left[2], right[2]]))
                model = mujoco.MjModel.from_xml_string(
                    f"<mujoco><option {extra}/><extension>{plugins}</extension><asset>{''.join(both)}</asset><worldbody>"
                    f'<body name="b">{right[0]}</body><body name="a"><freejoint/><inertial pos="0 0 0" mass="1" diaginertia="1 1 1"/>{left[0]}</body></worldbody></mujoco>'
                )
                ready = time.perf_counter() - clock
            except Exception as error:  # a method that cannot take the shape is a result, not a crash
                rows.append({"pair": [one, two], "method": label, "kind": kind, "failed": str(error)[:200]})
                print(label, "failed", str(error)[:160], flush=True)
                continue
            shape_contact.use(kind == "math")
            data = mujoco.MjData(model)

            def place(q: np.ndarray, at: np.ndarray, model: Any = model, data: Any = data) -> None:
                data.qpos[:3], data.qpos[3:] = at, q
                mujoco.mj_kinematics(model, data)
                mujoco.mj_comPos(model, data)

            def touching(model: Any = model, data: Any = data) -> bool:
                mujoco.mj_collision(model, data)
                return data.ncon > 0 and float(data.contact.dist.min()) <= 0.0

            errors, cost, close = [], [], []
            for q, way, start, touch in trials:
                errors.append(_error(lambda s: (place(q, start + way * s), touching())[1], touch))  # noqa: B023
                for past, into in ((0.0005, cost), (-0.003, close)):
                    place(q, start + way * (touch + past))
                    touching()
                    clock = time.perf_counter()
                    for _ in range(20):
                        mujoco.mj_collision(model, data)
                    into.append((time.perf_counter() - clock) / 20)
            size = np.abs(errors)
            row = {
                "pair": [one, two], "method": label, "kind": kind, "setting": setting, "points": points,
                "ready_s": ready, "poses": poses,
                "mean_error_m": float(size.mean()), "median_error_m": float(np.median(size)),
                "p95_error_m": float(np.quantile(size, 0.95)), "worst_error_m": float(size.max()),
                "touching_us": float(np.mean(cost) * 1e6), "near_us": float(np.mean(close) * 1e6),
                "errors_m": [round(float(e), 6) for e in errors],
            }
            rows.append(row)
            print(f"{label:32s} mean {row['mean_error_m'] * 1e3:7.3f}  median {row['median_error_m'] * 1e3:7.3f}  p95 {row['p95_error_m'] * 1e3:7.3f} mm   "
                  f"touching {row['touching_us']:8.1f}  near {row['near_us']:8.1f} us  ready {ready:6.1f} s", flush=True)
            out.write_text(json.dumps(rows))


def _error(touches: Callable[[float], bool], truth: float) -> float:
    """Metres late (above zero) or early (below) that a method reports first touch."""

    steps = [*np.arange(-EARLY_M, -0.010, 0.001), *np.arange(-0.010, LATE_M + 1e-9, 0.00025)]
    before = None
    for s in steps:
        if touches(truth + s):
            if before is None:
                return -EARLY_M
            low, high = before, s
            while high - low > 5e-6:
                middle = (low + high) / 2
                low, high = (low, middle) if touches(truth + middle) else (middle, high)
            return float(high)
        before = s
    return LATE_M


if __name__ == "__main__":
    from physical_agent.harness_gate import get_and_acknowledge

    get_and_acknowledge(echo=False)
    run(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 60)
