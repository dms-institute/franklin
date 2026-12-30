"""The same room, as a robot feels it.

Contact in MuJoCo is computed from the recipes the picture is drawn from, by
``physical_agent.hardware.shape_contact``, so there is no second, simplified
copy of a shape to drift out of step. Mass comes from the recipe's
own volume and a declared density.

Every number that comes out of here is from a simulator. None has been compared
with a real drawer, mug or arm.
"""

# ruff: noqa: E501  (MuJoCo markup and code templates read better unbroken)
from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from physical_agent.hardware import implicit as sdf
from physical_agent.hardware.shape_contact import QUIET, Shapes, mass_of, use

from . import room as rooms

# Declared, not measured.
DENSITY = {"mug": 2350.0, "ball": 900.0, "drawer": 520.0}
FRICTION = {"robot left": 1.0, "robot right": 1.0, "mug": 0.6, "drawer": 0.5, "ball": 0.6}
STEP_S = 0.002


def feel(recipe: dict[str, Any]) -> dict[str, Any]:
    """The recipe without relief too fine for a contact to notice."""

    return sdf.smoothed(recipe, shortest_m=0.02, tallest_m=0.0021)[0]


def parts_of(thing: dict[str, Any]) -> list[dict[str, Any]]:
    """One recipe per contact shape: a plain union is felt piece by piece."""

    out: list[dict[str, Any]] = []
    for part in thing["parts"]:
        recipe = feel(part["recipe"])
        out.extend(recipe["of"] if recipe["op"] == "union" else [recipe])
    return out


def _vector(v: Sequence[float]) -> str:
    return " ".join(repr(float(x)) for x in v)


class Scene:
    """Builds the MuJoCo model for a room, with math shapes or with triangles."""

    hull_points: int | None = (
        None  # most points MuJoCo keeps per convex triangle piece; None keeps all
    )
    gap_m: float | None = None  # spacing of the points that look for contact; None picks per shape
    own_finder = True  # False hands these shapes to MuJoCo's own random search

    def __init__(
        self, room: dict[str, Any], folder: str | Path, meshes: dict[str, list[str]] | None = None
    ) -> None:
        self.room, self.folder, self.meshes = room, Path(folder), meshes
        self.folder.mkdir(parents=True, exist_ok=True)
        self.things = {o["id"]: o for o in room["objects"]}
        self.shapes = Shapes(self.folder, gap_m=self.gap_m)
        self.assets = self.shapes.assets

    def geoms(self, name: str, kind: int, against: int, *, friction: float | None = None) -> str:
        """Contact shapes of one object, in its own frame."""

        out = []
        mu = FRICTION.get(name, 0.6) if friction is None else friction
        common = (
            f'contype="{kind}" conaffinity="{against}" mass="0" condim="4" '
            f'friction="{mu!r} 0.005 0.0001"'
        )
        if self.meshes is not None:
            for i, file in enumerate(self.meshes[name]):
                asset = f"{name.replace(' ', '_')}_{i}"
                most = f' maxhullvert="{self.hull_points}"' if self.hull_points else ""
                self.assets[asset] = f'<mesh name="{asset}" file="{file}"{most}/>'
                out.append(f'<geom name="{name}:{i}" type="mesh" mesh="{asset}" {common}/>')
            return "".join(out)
        for i, recipe in enumerate(parts_of(self.things[name])):
            out.append(self.shapes.geom(recipe, f'name="{name}:{i}" {common}'))
        use(self.own_finder)
        return "".join(out)

    def inertial(self, name: str) -> str:
        recipes = [feel(p["recipe"]) for p in self.things[name]["parts"]]
        recipe = recipes[0] if len(recipes) == 1 else {"op": "union", "of": recipes}
        mass, centre, inertia = mass_of(recipe, DENSITY[name])
        full = [
            inertia[0, 0],
            inertia[1, 1],
            inertia[2, 2],
            inertia[0, 1],
            inertia[0, 2],
            inertia[1, 2],
        ]
        return f'<inertial pos="{_vector(centre)}" mass="{mass!r}" fullinertia="{_vector(full)}"/>'

    def place(self, name: str) -> str:
        o = self.things[name]
        return f'pos="{_vector(o["at"])}" euler="0 0 {float(o["turn"])!r}"'

    def xml(
        self,
        *,
        robot: bool = True,
        friction: float | None = None,
        still: Sequence[str] = ("table", "cabinet"),
        loose: Sequence[str] = ("mug", "ball"),
    ) -> str:
        """kinds: 1 furniture, 2 loose things and the drawer, 4 the arm."""

        body = [
            '<geom name="floor" type="plane" size="5 5 .1" contype="1" conaffinity="6" friction="0.7 0.005 0.0001"/>'
        ]
        for name in still:
            body.append(f'<body name="{name}" {self.place(name)}>{self.geoms(name, 1, 6)}</body>')
        if "cabinet" in still:
            # The runners: 26 cm of travel, a little drag. The box never rubs the carcass.
            body.append(
                f'<body name="drawer" {self.place("drawer")}>{self.inertial("drawer")}'
                '<joint name="drawer" type="slide" axis="-1 0 0" range="0 0.26" damping="6" frictionloss="2.5"/>'
                f"{self.geoms('drawer', 2, 4, friction=friction)}</body>"
            )
        for name in loose:
            body.append(
                f'<body name="{name}" {self.place(name)}><freejoint name="{name}"/>'
                f"{self.inertial(name)}{self.geoms(name, 2, 7, friction=friction)}</body>"
            )
        drive = ""
        if robot:
            weights = [2.6, 2.4, 1.6, 0.9, 0.7]
            size = [0.012, 0.016, 0.006, 0.002, 0.0012]
            tail = ""
            text = ""
            for i, j in enumerate(self.room["joints"]):
                at = np.asarray(self.room["robot_at"]) if i == 0 else np.asarray(j["at"])
                axis = {"y": "0 1 0", "z": "0 0 1"}[j["axis"]]
                name = "robot " + j["name"]
                w, k = (weights[i], size[i]) if i < 5 else (0.45, 0.0008)
                text += (
                    f'<body name="{name}" pos="{_vector(at)}" gravcomp="1">'
                    f'<inertial pos="0 0 {0.05 if i else 0.08}" mass="{w}" diaginertia="{k} {k} {k}"/>'
                    f'<joint name="{j["name"]}" axis="{axis}" range="{_vector(j["limits"])}" armature="0.08" damping="1"/>'
                    f"{self.geoms(name, 4, 3) if i else ''}"
                )
                tail += "</body>"
                drive += (
                    f'<position name="{j["name"]}" joint="{j["name"]}" kp="{[900, 900, 700, 250, 250, 120][i]}" '
                    f'kv="{[60, 60, 46, 16, 16, 8][i]}" forcerange="-{[90, 90, 70, 28, 28, 14][i]} {[90, 90, 70, 28, 28, 14][i]}"/>'
                )
            for side, sign in (("left", 1), ("right", -1)):
                text += (
                    f'<body name="robot {side}" gravcomp="1"><inertial pos="0 {sign * 0.01} 0.1" mass="0.06" diaginertia="3e-5 3e-5 1e-5"/>'
                    f'<joint name="{side}" type="slide" axis="0 {sign} 0" range="0 {rooms.FINGER_OPEN}" armature="0.05" damping="2"/>'
                    f"{self.geoms('robot ' + side, 4, 3, friction=friction)}</body>"
                )
                drive += (
                    f'<position name="{side}" joint="{side}" kp="600" kv="14" forcerange="-14 14"/>'
                )
            text += f'<site name="grip" pos="0 0 {rooms.GRIP_POINT}"/>'
            body.append(text + tail)
        runners = '<exclude body1="cabinet" body2="drawer"/>' if "cabinet" in still else ""
        apart = "".join(
            f'<exclude body1="robot {a}" body2="robot {b}"/>'
            for a, b in (("left", "hand"), ("right", "hand"))
        )
        return (
            f'<mujoco><compiler angle="radian" meshdir="{self.folder}"/>'
            f'<option timestep="{STEP_S}" integrator="implicitfast" cone="elliptic" impratio="10" sdf_iterations="10" sdf_initpoints="40"/>'
            f"{QUIET}{self.shapes.extension()}<asset>{''.join(self.assets.values())}</asset>"
            f"<worldbody>{''.join(body)}</worldbody><contact>{apart if robot else ''}{runners}</contact>"
            f"<actuator>{drive}</actuator></mujoco>"
        )


def rotation(yaw: float = 0.0, roll: float = 0.0) -> np.ndarray:
    """The hand pointing level along +x turned by ``yaw``; fingers level, or rolled."""

    level = np.array([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]])
    c, s = math.cos(yaw), math.sin(yaw)
    a, b = math.cos(roll), math.sin(roll)
    return (
        np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        @ level
        @ np.array([[a, -b, 0], [b, a, 0], [0, 0, 1]])
    )


class Reach:
    """Joint angles that put the grip point somewhere, by small corrected steps."""

    def __init__(self, model: Any) -> None:
        import mujoco

        self.m, self.d, self.mj = model, mujoco.MjData(model), mujoco
        self.site = model.site("grip").id
        self.q = [
            int(model.joint(n).qposadr[0])
            for n in ("turn", "shoulder", "elbow", "forearm", "wrist", "hand")
        ]
        self.v = [
            int(model.joint(n).dofadr[0])
            for n in ("turn", "shoulder", "elbow", "forearm", "wrist", "hand")
        ]

    def solve(
        self, start: np.ndarray, at: Sequence[float], turn: np.ndarray, rounds: int = 60
    ) -> tuple[np.ndarray, float]:
        q = np.array(start, dtype=float)
        jp, jr = np.zeros((3, self.m.nv)), np.zeros((3, self.m.nv))
        away = np.inf
        for _ in range(rounds):
            self.d.qpos[self.q] = q
            self.mj.mj_kinematics(self.m, self.d)
            self.mj.mj_comPos(self.m, self.d)
            now = self.d.site_xmat[self.site].reshape(3, 3)
            miss = turn @ now.T
            twist = 0.5 * np.array(
                [miss[2, 1] - miss[1, 2], miss[0, 2] - miss[2, 0], miss[1, 0] - miss[0, 1]]
            )
            error = np.concatenate([np.asarray(at) - self.d.site_xpos[self.site], 0.3 * twist])
            away = float(np.linalg.norm(error))
            if away < 1e-6:
                break
            self.mj.mj_jacSite(self.m, self.d, jp, jr, self.site)
            j = np.vstack([jp[:, self.v], 0.3 * jr[:, self.v]])
            step = j.T @ np.linalg.solve(j @ j.T + 1e-6 * np.eye(6), error)
            q += step * min(1.0, 0.25 / max(np.abs(step).max(), 1e-9))
            q = np.clip(
                q,
                self.m.jnt_range[:, 0][
                    [
                        self.m.joint(n).id
                        for n in ("turn", "shoulder", "elbow", "forearm", "wrist", "hand")
                    ]
                ],
                self.m.jnt_range[:, 1][
                    [
                        self.m.joint(n).id
                        for n in ("turn", "shoulder", "elbow", "forearm", "wrist", "hand")
                    ]
                ],
            )
        return q, away
