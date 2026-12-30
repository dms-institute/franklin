"""The arm opens a drawer and lifts a mug, held only by contact and friction.

There is no weld, no attachment and no hidden help: the check at the end looks
for them in the compiled model, and the same moves are repeated with slippery
fingers, where they must fail.
"""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import room as rooms
from .physics import STEP_S, Reach, Scene, rotation

REST = np.array([0.0, 0.10, 2.30, 0.0, math.pi / 2 - 2.40, 0.0])
OPEN = rooms.FINGER_OPEN
FRAME_S = 1 / 60


def moves() -> list[tuple[str, float, tuple[float, float, float], np.ndarray, float, float]]:
    """name, seconds, grip point, hand turn, finger opening asked for, drawer pull expected."""

    hx, hy, hz = rooms.DRAWER_HANDLE
    mx, my, mz = rooms.MUG
    flat, upright = rotation(0.0, math.pi / 2), rotation(0.0, 0.0)
    grip = mz + 0.052
    pull = 0.17
    return [
        ("reach for the handle", 1.6, (hx - 0.10, hy, hz), flat, 0.030, 0),
        ("around the handle", 0.8, (hx, hy, hz), flat, 0.030, 0),
        ("squeeze", 0.5, (hx, hy, hz), flat, -0.012, 0),
        ("pull the drawer", 1.8, (hx - pull, hy, hz), flat, -0.012, pull),
        ("let go", 0.5, (hx - pull, hy, hz), flat, 0.030, pull),
        ("back off", 0.7, (hx - pull - 0.075, hy, hz), flat, 0.030, pull),
        ("up", 1.0, (hx - pull - 0.075, hy, grip + 0.06), flat, OPEN, pull),
        ("turn", 1.0, (hx - pull - 0.03, hy - 0.10, grip + 0.06), upright, OPEN, pull),
        ("across", 1.2, (mx - 0.13, my, grip), upright, OPEN, pull),
        ("around the mug", 1.1, (mx, my, grip), upright, OPEN, pull),
        ("squeeze the mug", 0.6, (mx, my, grip), upright, 0.028, pull),
        ("lift", 1.2, (mx - 0.07, my, grip + 0.12), upright, 0.028, pull),
        ("carry", 1.4, (mx - 0.14, my, grip + 0.20), upright, 0.028, pull),
        ("hold still", 2.0, (mx - 0.14, my, grip + 0.20), upright, 0.028, pull),
    ]


def perform(
    room: dict[str, Any],
    folder: str | Path,
    *,
    friction: float | None = None,
    meshes: dict[str, list[str]] | None = None,
    record: bool = False,
) -> dict[str, Any]:
    import mujoco

    built = time.perf_counter()
    scene = Scene(room, folder, meshes)
    model = mujoco.MjModel.from_xml_string(scene.xml(friction=friction))
    built = time.perf_counter() - built
    data = mujoco.MjData(model)
    reach = Reach(model)
    data.qpos[reach.q] = REST
    fingers = [int(model.joint(n).qposadr[0]) for n in ("left", "right")]
    data.qpos[fingers] = OPEN
    data.ctrl[:6], data.ctrl[6:] = REST, OPEN
    mujoco.mj_forward(model, data)

    drawer = int(model.joint("drawer").qposadr[0])
    mug = model.body("mug").id
    hand = model.body("robot hand").id
    names = [model.body(int(b)).name for b in model.geom_bodyid]
    q, at = REST.copy(), data.site("grip").xpos.copy()
    turn = data.site("grip").xmat.reshape(3, 3).copy()
    opening, missed = OPEN, 0.0
    frames, events = [], []
    mug_start = data.xpos[mug].copy()
    touching = {"drawer": 0, "mug": 0}
    deepest = 0.0
    slip_from = None
    contacts, steps, spent, due = 0, 0, 0.0, 0.0
    seat = None
    for name, seconds, goal, facing, wide, _ in moves():
        start, from_turn, from_open = at.copy(), turn, opening
        miss = facing @ from_turn.T
        angle = math.acos(max(-1.0, min(1.0, (np.trace(miss) - 1) / 2)))
        axis = np.array([miss[2, 1] - miss[1, 2], miss[0, 2] - miss[2, 0], miss[1, 0] - miss[0, 1]])
        axis = axis / max(np.linalg.norm(axis), 1e-12)
        count, worst = round(seconds / STEP_S), 0.0
        for i in range(count):
            u = (i + 1) / count
            u = u * u * u * (10 - 15 * u + 6 * u * u)
            if i % 5 == 0:
                at = start + (np.asarray(goal) - start) * u
                a = angle * u
                k = np.array(
                    [[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]]
                )
                turn = (np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k) @ from_turn
                q, away = reach.solve(q, at, turn, 12)
                worst = max(worst, away)
                opening = from_open + (wide - from_open) * u
                data.ctrl[:6] = q
                data.ctrl[6:] = opening
            clock = time.perf_counter()
            mujoco.mj_step(model, data)
            spent += time.perf_counter() - clock
            steps += 1
            contacts += data.ncon
            for c in range(data.ncon):
                pair = {names[data.contact.geom1[c]], names[data.contact.geom2[c]]}
                held = pair & {"robot left", "robot right"}
                for thing in touching:
                    if thing in pair and held:
                        touching[thing] += 1
                if held or "mug" in pair:
                    deepest = min(deepest, float(data.contact.dist[c]))
            if record and data.time >= due:
                due += FRAME_S
                frames.append(
                    {
                        "q": [round(float(v), 5) for v in data.qpos[reach.q]],
                        "f": [round(float(v), 5) for v in data.qpos[fingers]],
                        "drawer": round(float(data.qpos[drawer]), 5),
                        "mug": [round(float(v), 5) for v in (*data.xpos[mug], *data.xquat[mug])],
                    }
                )
            if not np.isfinite(data.qpos).all():
                raise RuntimeError(f"the simulation blew up during '{name}'")
        missed = max(missed, worst)
        events.append(
            {
                "move": name,
                "worst_reach_error_m": round(worst, 5),
                "until_s": round(float(data.time), 3),
                "drawer_open_m": float(data.qpos[drawer]),
                "mug_raised_m": float(data.xpos[mug][2] - mug_start[2]),
            }
        )
        rel = data.xmat[hand].reshape(3, 3).T @ (data.xpos[mug] - data.xpos[hand])
        if name == "squeeze the mug":
            seat = rel
        if name == "carry":
            slip_from = rel
    end = data.xmat[hand].reshape(3, 3).T @ (data.xpos[mug] - data.xpos[hand])
    pulled = next(e["drawer_open_m"] for e in events if e["move"] == "pull the drawer")
    up = data.xmat[mug].reshape(3, 3)[2, 2]
    held = float(data.xpos[mug][2] - mug_start[2])
    return {
        "contact": "math shapes" if meshes is None else "triangles in convex pieces",
        "finger_friction": friction if friction is not None else "declared",
        "drawer_open_m": pulled,
        "drawer_after_letting_go_m": float(data.qpos[drawer]),
        "mug_raised_m": held,
        "mug_tilt_deg": math.degrees(math.acos(max(-1.0, min(1.0, up)))),
        "mug_moved_in_hand_during_lift_m": float(np.linalg.norm(slip_from - seat)),
        "mug_moved_in_hand_while_held_2s_m": float(np.linalg.norm(end - slip_from)),
        "ok": bool(pulled > 0.15 and data.qpos[drawer] > 0.15 and held > 0.15 and missed < 0.005),
        "glue": {
            "welds_or_equalities": int(model.neq),
            "tendons": int(model.ntendon),
            "mug_joint": "free" if model.jnt_type[model.body("mug").jntadr[0]] == 0 else "not free",
        },
        "finger_contacts": touching,
        "deepest_overlap_m": -deepest,
        "worst_reach_error_m": missed,
        "steps": steps,
        "step_ms": 1000 * spent / steps,
        "times_faster_than_real": steps * STEP_S / spent,
        "mean_contacts": contacts / steps,
        "geoms": int(model.ngeom),
        "build_s": built,
        "events": events,
        **({"frames": frames} if record else {}),
    }


def through_the_table(
    folder: str | Path,
    holes: list[dict[str, float]],
    where: tuple[float, float],
    meshes: dict[str, list[str]] | None = None,
    seconds: float = 3.0,
) -> dict[str, Any]:
    """Drop the ball over a spot on the table, with whatever holes the recipe has."""

    import mujoco

    clock = time.perf_counter()
    scene = Scene(rooms.build(holes), folder, meshes)
    model = mujoco.MjModel.from_xml_string(
        scene.xml(robot=False, still=("table",), loose=("ball",))
    )
    built = time.perf_counter() - clock
    data = mujoco.MjData(model)
    start = [rooms.TABLE[0] + where[0], rooms.TABLE[1] + where[1], rooms.TABLE_TOP + 0.30]
    data.qpos[:3] = start
    deepest, spent = 0.0, 0.0
    steps = round(seconds / STEP_S)
    for _ in range(steps):
        clock = time.perf_counter()
        mujoco.mj_step(model, data)
        spent += time.perf_counter() - clock
        deepest = min([deepest, *(float(d) for d in data.contact.dist[: data.ncon])])
    return {
        "holes": holes,
        "dropped_at": start,
        "ended_at": [float(v) for v in data.qpos[:3]],
        "went_through": bool(data.qpos[2] < rooms.TABLE_TOP - 0.1),
        "deepest_overlap_m": -deepest,
        "speed_m_s": float(np.linalg.norm(data.qvel[:3])),
        "build_s": built,
        "step_ms": 1000 * spent / steps,
    }
