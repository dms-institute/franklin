# SPDX-License-Identifier: Apache-2.0
"""A trial of the memory in a simulated flat: a camera walks through, some things are moved, and
it walks through again. Pictures, distances and what is hidden behind what come from MuJoCo's
renderer. The detector is simulated: it misses things, misjudges them and sees some that are not
there. So the figures say how the memory works, and nothing about a real place or detector."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from .locate import Finder, Lens
from .memory import Memory
from .place import Place, parse
from .scan import _CODES, _quaternion

START = 1_700_000_000.0  # A time in the past, so that simulated times are never in the future.
SIZE, ACROSS_DEG, EYE_M, SQUARE_M = (960, 720), 78.0, 1.25, 0.15
MOVED, HIDDEN = 10, 2  # Things moved between walks, and how many of these out of sight.

# kind, size (width, height, depth), color
LOOSE: list[tuple[str, tuple[float, float, float], tuple[int, int, int]]] = [
    ("cup", (0.09, 0.10, 0.09), (235, 235, 230)), ("cup", (0.08, 0.09, 0.08), (40, 90, 170)),
    ("cup", (0.09, 0.10, 0.09), (190, 50, 40)), ("cup", (0.09, 0.10, 0.09), (232, 233, 228)),
    ("bowl", (0.17, 0.07, 0.17), (225, 215, 190)), ("bowl", (0.15, 0.07, 0.15), (60, 120, 90)),
    ("bottle", (0.07, 0.27, 0.07), (30, 90, 50)), ("bottle", (0.07, 0.24, 0.07), (120, 160, 190)),
    ("keys", (0.09, 0.03, 0.07), (150, 140, 90)), ("phone", (0.08, 0.02, 0.15), (25, 25, 30)),
    ("book", (0.15, 0.04, 0.21), (140, 40, 40)), ("book", (0.14, 0.03, 0.20), (40, 60, 120)),
    ("book", (0.17, 0.05, 0.24), (200, 170, 60)), ("laptop", (0.32, 0.03, 0.23), (90, 92, 96)),
    ("remote", (0.05, 0.03, 0.18), (35, 35, 38)), ("vase", (0.14, 0.28, 0.14), (170, 110, 80)),
    ("box", (0.35, 0.25, 0.30), (170, 130, 85)), ("bag", (0.35, 0.35, 0.18), (70, 75, 60)),
    ("shoes", (0.24, 0.12, 0.28), (80, 60, 50)), ("ball", (0.20, 0.20, 0.20), (220, 120, 40)),
    ("plant", (0.25, 0.45, 0.25), (60, 110, 50)), ("chair", (0.44, 0.88, 0.46), (120, 90, 60)),
    ("chair", (0.44, 0.88, 0.46), (118, 92, 61)), ("stool", (0.36, 0.45, 0.36), (200, 200, 195)),
    ("kettle", (0.20, 0.22, 0.16), (180, 182, 185)), ("bin", (0.26, 0.36, 0.26), (95, 98, 102)),
]
ON_FLOOR = {"box", "bag", "shoes", "ball", "chair", "stool", "bin", "plant"}
# kind, room, x, z, width, depth, height, turn
FURNITURE = [
    ("dining table", "living", 1.9, 1.5, 1.5, 0.85, 0.74, 0.0),
    ("sofa", "living", 4.3, 3.55, 1.9, 0.85, 0.80, 0.0),
    ("coffee table", "living", 4.3, 2.35, 1.0, 0.55, 0.42, 0.0),
    ("counter", "kitchen", 7.6, 0.45, 2.6, 0.60, 0.90, 0.0),
    ("desk", "bed", 7.0, 6.65, 1.3, 0.60, 0.74, 0.0),
    ("bed", "bed", 9.0, 5.6, 1.5, 2.0, 0.50, 0.0),
    ("nightstand", "bed", 9.95, 6.75, 0.40, 0.40, 0.50, 0.0),
    ("shelf", "living", 0.25, 3.0, 0.35, 1.2, 0.80, 0.0),
]
ROOMS = [("living", "Living room", (0, 0, 6.0, 4.2)), ("kitchen", "Kitchen", (6.0, 0, 4.4, 3.4)),
         ("bed", "Bedroom", (6.0, 3.4, 4.4, 3.8))]
DOORS = [("x", 6.0, 1.2, 2.15), ("z", 3.4, 7.6, 8.5)]
WALK = [(0.8, 3.7), (2.9, 2.6), (2.9, 0.6), (1.0, 0.5), (0.9, 2.4), (3.2, 2.2), (5.3, 1.7),
        (6.7, 1.7), (8.0, 1.9), (9.6, 1.6), (9.6, 2.7), (8.05, 2.6), (8.05, 4.2), (7.0, 5.4),
        (7.6, 6.0), (7.7, 4.4), (9.9, 4.1), (8.05, 3.9), (8.05, 2.4), (6.5, 1.7), (4.6, 1.2)]


@dataclass
class Body:
    id: int
    kind: str
    size: tuple[float, float, float]
    tone: tuple[int, int, int]
    at: np.ndarray = field(default_factory=lambda: np.zeros(3))
    turn: float = 0.0
    on: str = "floor"
    hidden: bool = False


def _sheets(rng: np.random.Generator) -> list[dict[str, Any]]:
    """Sheets on the walls as a scan would list them, before its error is added."""
    turns = {"x0": np.pi / 2, "x1": -np.pi / 2, "z0": 0.0, "z1": np.pi}
    out = []
    for r, (_, _, (x, z, w, d)) in enumerate(ROOMS):
        for i, (side, share) in enumerate((("x0", 0.62), ("x1", 0.75), ("z0", 0.3), ("z1", 0.35),
                                           ("z0", 0.8), ("z1", 0.85))):
            along = share * (d if side[0] == "x" else w)
            spot = {"x0": (x + 0.065, z + along), "x1": (x + w - 0.065, z + along),
                    "z0": (x + along, z + 0.065), "z1": (x + along, z + d - 0.065)}[side]
            turn = cv2.Rodrigues(np.array([0, turns[side], 0], float))[0]
            out.append({"id": 6 * r + i + 1, "square_m": SQUARE_M,
                        "position": [spot[0], float(rng.uniform(1.35, 1.75)), spot[1]],
                        "rotation": _quaternion(turn), "sd_m": 0.008})
    return out


class Flat:
    """The simulated flat, with its true state."""

    def __init__(self, seed: int, sheets: bool = True) -> None:
        self.rng = np.random.default_rng(seed)
        self.sheets = _sheets(self.rng)
        self.shown = sheets
        self.bodies = [Body(i, *one) for i, one in enumerate(LOOSE)]
        for body in self.bodies:
            self._put(body)
        self._build()

    def place(self) -> Place:
        """What a scan would have told: the sheets with an error of 8 mm."""
        told = [s | {"position": [v + float(self.rng.normal(0, 0.008)) for v in s["position"]]}
                for s in self.sheets]
        return parse({
            "schema": "franklin.environments.place.v1", "name": "Simulated flat",
            "source": "Simulated for a trial.", "ceiling_m": 2.5,
            "rooms": [{"id": i, "name": n, "box": list(b), "scanned": True} for i, n, b in ROOMS],
            "openings": [{"axis": a, "c": c, "a": p, "b": q, "y0": 0, "y1": 2.05, "kind": "need",
                          "state": "open"} for a, c, p, q in DOORS],
            "things": [{"kind": k, "room": r, "x": x, "z": z, "y": 0, "w": w, "d": d, "h": h,
                        "turn": t} for k, r, x, z, w, d, h, t in FURNITURE],
            "sheets": told if self.shown else []})

    def _put(self, body: Body) -> None:
        """Lay a thing somewhere sensible, clear of the others."""
        old = body.at.copy()
        for _ in range(4000):
            body.turn = float(self.rng.uniform(-np.pi, np.pi))
            if body.kind in ON_FLOOR:
                _, _, (x, z, w, d) = ROOMS[self.rng.integers(len(ROOMS))]
                at = np.array([self.rng.uniform(x + 0.35, x + w - 0.35), body.size[1] / 2,
                               self.rng.uniform(z + 0.35, z + d - 0.35)])
                body.on = "floor"
                near = min(self._from_walk(at[[0, 2]]), min(
                    math.hypot(max(0, abs(at[0] - f[2]) - f[4] / 2),
                               max(0, abs(at[2] - f[3]) - f[5] / 2)) for f in FURNITURE))
                if near < 0.32:
                    continue
            else:
                piece = FURNITURE[self.rng.integers(len(FURNITURE))]
                if piece[0] == "sofa":
                    continue
                x = self.rng.uniform(-1, 1) * (piece[4] / 2 - 0.12)
                z = self.rng.uniform(-1, 1) * (piece[5] / 2 - 0.12)
                at = np.array([piece[2] + x, piece[6] + body.size[1] / 2, piece[3] + z])
                body.on = piece[0]
            wide = math.hypot(body.size[0], body.size[2]) / 2
            if old.any() and np.linalg.norm(at - old) < 0.6:
                continue
            if all(np.linalg.norm((at - o.at)[[0, 2]]) > wide + math.hypot(
                    o.size[0], o.size[2]) / 2 + 0.02 for o in self.bodies
                    if o is not body and o.at.any()):
                body.at = at
                return
        raise RuntimeError("the simulated flat is too full")

    @staticmethod
    def _from_walk(at: np.ndarray) -> float:
        best = 9.0
        for a, b in zip(np.array(WALK[:-1]), np.array(WALK[1:]), strict=True):
            t = np.clip((at - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
            best = min(best, float(np.linalg.norm(a + t * (b - a) - at)))
        return best

    def move(self) -> list[int]:
        """Move some things, and take two of these out of sight."""
        chosen = [int(i) for i in self.rng.permutation(len(self.bodies))[:MOVED]]
        for i in chosen:
            self._put(self.bodies[i])
        for i in chosen[:HIDDEN]:
            self.bodies[i].hidden = True
        self._build()
        return chosen

    # The picture

    def _build(self) -> None:
        os.environ.setdefault("MUJOCO_GL", "egl")
        import mujoco

        boxes, high = [], 2.5

        def box(at, half, tone, name="", turn=0.0) -> None:  # noqa: ANN001
            x, y, z = at
            boxes.append(
                f'<geom {f"name={chr(34)}{name}{chr(34)}" if name else ""} type="box" '
                f'pos="{x:.4f} {-z:.4f} {y:.4f}" size="{half[0]:.4f} {half[2]:.4f} {half[1]:.4f}" '
                f'euler="0 0 {turn:.4f}" rgba="{tone[0]/255:.3f} {tone[1]/255:.3f} '
                f'{tone[2]/255:.3f} 1"/>')

        def wall(axis: str, c: float, a: float, b: float) -> None:
            spans, start = [], a
            for door, dc, da, db in DOORS:
                if door == axis and dc == c and da >= a and db <= b:
                    spans += [(start, da, 0, high), (da, db, 2.05, high)]
                    start = db
            for p, q, low, top in [*spans, (start, b, 0, high)]:
                m, h = (p + q) / 2, (q - p) / 2
                at = (c, (low + top) / 2, m) if axis == "x" else (m, (low + top) / 2, c)
                half = (0.06, (top - low) / 2, h) if axis == "x" else (h, (top - low) / 2, 0.06)
                box(at, half, (216, 212, 204))

        wall("x", 0, 0, 4.2), wall("x", 6.0, 0, 7.2), wall("x", 10.4, 0, 7.2)
        wall("z", 0, 0, 10.4), wall("z", 4.2, 0, 6.0), wall("z", 3.4, 6.0, 10.4)
        wall("z", 7.2, 6.0, 10.4)
        box((5.2, -0.05, 3.6), (5.3, 0.05, 3.7), (150, 120, 90))
        for kind, _, x, z, w, d, h, _ in FURNITURE:
            if kind in ("dining table", "coffee table", "desk"):
                box((x, h - 0.02, z), (w / 2, 0.02, d / 2), (125, 85, 55))
                for i in (-1, 1):
                    for j in (-1, 1):
                        box((x + i * (w / 2 - 0.04), h / 2 - 0.02, z + j * (d / 2 - 0.04)),
                            (0.025, h / 2 - 0.02, 0.025), (110, 75, 50))
            elif kind == "sofa":
                box((x, 0.22, z), (w / 2, 0.22, d / 2), (90, 100, 115))
                box((x, 0.6, z + d / 2 - 0.1), (w / 2, 0.2, 0.1), (90, 100, 115))
            else:
                box((x, h / 2, z), (w / 2, h / 2, d / 2), (170, 165, 155))
        for body in self.bodies:
            if not body.hidden:
                box(body.at, np.array(body.size) / 2, body.tone, f"loose{body.id}", body.turn)
        assets, tags = [], []
        for sheet in self.sheets if self.shown else []:
            cells = cv2.aruco.generateImageMarker(_CODES, sheet["id"], 256)
            page = np.full((320, 320), 255, np.uint8)
            page[32:288, 32:288] = cells
            half, n = SQUARE_M * 0.625, sheet["id"]
            assets.append(f'<texture name="t{n}" type="2d" file="t{n}.png"/><material name="m{n}" '
                          f'texture="t{n}" specular="0"/><mesh name="q{n}" inertia="shell" '
                          f'vertex="{-half} {half} 0 {half} {half} 0 {half} {-half} 0 {-half} '
                          f'{-half} 0 {-half} {half} -.002 {half} {half} -.002 {half} {-half} '
                          f'-.002 {-half} {-half} -.002" texcoord="0 0 1 0 1 1 0 1 0 0 1 0 1 1 '
                          '0 1" face="0 2 1 0 3 2 4 5 6 4 6 7 0 1 5 0 5 4 1 2 6 1 6 5 2 3 7 2 7 6 '
                          '3 0 4 3 4 7"/>')
            files = self.__dict__.setdefault("files", {})
            files[f"t{n}.png"] = cv2.imencode(".png", page)[1].tobytes()
            x, y, z = sheet["position"]
            # y up in the place is z up in MuJoCo: a quarter turn about x.
            w, a, b, c = sheet["rotation"]
            s = math.sqrt(0.5)
            tilt = (s * (w - a), s * (w + a), s * (b - c), s * (b + c))
            tags.append(f'<geom type="mesh" mesh="q{n}" material="m{n}" pos="{x:.4f} {-z:.4f} '
                        f'{y:.4f}" quat="{" ".join(f"{v:.6f}" for v in tilt)}" contype="0" '
                        'conaffinity="0"/>')
        up = math.degrees(2 * math.atan(math.tan(math.radians(ACROSS_DEG) / 2) * SIZE[1] / SIZE[0]))
        lights = "".join(f'<light pos="{x} {-z} 2.4" dir="0 0 -1" cutoff="80" castshadow="false" '
                         'diffuse=".5 .5 .5" specular="0 0 0"/>' for x, z in (
                             (3, 2), (8.2, 1.7), (8.2, 5.3)))
        text = (f'<mujoco><compiler angle="radian"/><visual><global offwidth="{SIZE[0]}" '
                f'offheight="{SIZE[1]}"/><headlight ambient=".45 .45 .45" diffuse=".2 .2 .2" '
                'specular="0 0 0"/><quality offsamples="8"/><map znear="0.01" zfar="40"/></visual>'
                f'<asset>{"".join(assets)}</asset><worldbody>{lights}{"".join(boxes)}'
                f'{"".join(tags)}<body name="eye" mocap="true"><camera name="eye" fovy="{up}"/>'
                '</body></worldbody></mujoco>')
        self.close()
        self.model = mujoco.MjModel.from_xml_string(text, self.__dict__.get("files", {}))
        self.data = mujoco.MjData(self.model)
        self.render = mujoco.Renderer(self.model, SIZE[1], SIZE[0])
        self.which = {mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_GEOM, f"loose{b.id}"): b
                      for b in self.bodies if not b.hidden}

    def close(self) -> None:
        if self.__dict__.get("render"):
            self.render.close()
            self.render = None

    def shoot(self, at: np.ndarray, turn: np.ndarray
              ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The color picture (as OpenCV orders it), distances and geom numbers from a camera."""
        import mujoco

        to = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
        axes = np.stack([to @ turn[0], -(to @ turn[1]), -(to @ turn[2])], 1)
        quat = np.zeros(4)
        mujoco.mju_mat2Quat(quat, axes.ravel())
        self.data.mocap_pos[0], self.data.mocap_quat[0] = to @ at, quat
        mujoco.mj_forward(self.model, self.data)
        self.render.update_scene(self.data, "eye")
        color = self.render.render()[..., ::-1].copy()
        self.render.enable_depth_rendering()
        depth = self.render.render().copy()
        self.render.disable_depth_rendering()
        self.render.enable_segmentation_rendering()
        geoms = self.render.render()[..., 0].copy()
        self.render.disable_segmentation_rendering()
        return color, depth, geoms


def _facing(yaw: float, pitch: float) -> np.ndarray:
    ahead = np.array([math.sin(yaw) * math.cos(pitch), math.sin(pitch),
                      -math.cos(yaw) * math.cos(pitch)])
    right = np.cross(ahead, [0, 1.0, 0])
    right /= np.linalg.norm(right)
    return np.stack([right, np.cross(ahead, right), ahead])


def route(rng: np.random.Generator) -> list[tuple[np.ndarray, np.ndarray]]:
    """The camera's positions on one walk: a picture each 40 cm, and a look around at each
    corner of the way."""
    out, yaw = [], 0.0

    def add(at: np.ndarray, yaw: float) -> None:
        sway = rng.normal(0, 0.02, 3)
        out.append((np.array([at[0], EYE_M, at[1]]) + sway,
                    _facing(yaw, math.radians(-20 + rng.normal(0, 3)))))

    for a, b in zip(np.array(WALK[:-1]), np.array(WALK[1:]), strict=True):
        ahead = math.atan2(b[0] - a[0], -(b[1] - a[1]))
        for turn in np.arange(0, 2 * np.pi, np.pi / 4)[1:] if len(out) else [0.0]:
            add(a, yaw + turn)
        yaw = ahead
        for t in np.arange(0, 1, 0.4 / np.linalg.norm(b - a)):
            add(a + t * (b - a), yaw + rng.normal(0, 0.1))
    return out


FINDS = sorted({kind for kind, _, _ in LOOSE})


def look(flat: Flat, at: np.ndarray, turn: np.ndarray, depth: np.ndarray, geoms: np.ndarray,
         rng: np.random.Generator) -> tuple[list[dict[str, Any]], list[int | None]]:
    """The simulated detector: finds 85 of 100 things in plain view within about 4.5 m."""
    numbers, counts = np.unique(geoms, return_counts=True)
    seen, truth = [], []
    focal = SIZE[0] / 2 / math.tan(math.radians(ACROSS_DEG) / 2)
    for number, count in zip(numbers, counts, strict=True):
        body = flat.which.get(int(number))
        if body is None:
            continue
        off = turn @ (body.at - at)
        far = float(np.linalg.norm(off))
        w, h, d = body.size
        whole = (h * math.hypot(w, d) * 0.75 + w * d * abs(at[1] - body.at[1]) / far) * (
            focal / off[2]) ** 2 if off[2] > 0.1 else 1e9
        shown = min(1.0, count / (0.8 * whole))
        if far > 4.5 or count < 90 or shown < 0.35 or rng.random() > 0.85 * min(1, shown * 1.4):
            continue
        noise = rng.normal(0, 0.01 + 0.012 * far, 3) * [0.6, 0.6, 1]
        kind = body.kind if rng.random() > 0.03 else str(rng.choice(FINDS))
        tone = np.clip(np.array(body.tone) * rng.normal(1, 0.06) + rng.normal(0, 6, 3), 0, 255)
        seen.append({"kind": kind, "from_camera": [float(v) for v in off + noise],
                     "sd_m": 0.01 + 0.012 * far, "size": [float(v) for v in np.array(
                         body.size) * np.exp(rng.normal(0, 0.1, 3))],
                     "sure": float(rng.uniform(0.6, 0.97)), "tone": [int(v) for v in tone]})
        truth.append(body.id)
    if rng.random() < 0.02:  # Something that is not there.
        row, column = rng.integers(200, SIZE[1]), rng.integers(SIZE[0])
        far = float(depth[row, column])
        if 0.5 < far < 4:
            seen.append({"kind": str(rng.choice(FINDS)), "sure": float(rng.uniform(0.3, 0.6)),
                         "from_camera": [(column - SIZE[0] / 2) / focal * far,
                                         (row - SIZE[1] / 2) / focal * far, far], "sd_m": 0.06})
            truth.append(None)
    return seen, truth


def _coarse(depth: np.ndarray) -> list[list[float | None]]:
    """Distances in 24 rows of 32, the nearest in each patch, along the line of sight."""
    focal = SIZE[0] / 2 / math.tan(math.radians(ACROSS_DEG) / 2)
    v, u = np.mgrid[0:SIZE[1], 0:SIZE[0]]
    line = depth * np.sqrt(1 + ((u - SIZE[0] / 2) / focal) ** 2 + ((v - SIZE[1] / 2) / focal) ** 2)
    near = line.reshape(24, SIZE[1] // 24, 32, SIZE[0] // 32).min(axis=(1, 3))
    return [[round(float(v), 2) if v < 30 else None for v in row] for row in near]


class Walker:
    """A camera on a walk, with its own idea of where it is."""

    def __init__(self, flat: Flat, memory: Memory, finder: Finder, seed: int,
                 depth: bool) -> None:
        self.flat, self.memory, self.finder, self.depth = flat, memory, finder, depth
        self.rng = np.random.default_rng(seed)
        self.owner: dict[str, list[int | None]] = {}
        self.wrong = self.twins = self.right = self.false_gone = self.gone = 0
        self.errors: dict[str, list[tuple[float, float, float]]] = {}
        self.lost = self.frames = 0

    def walk(self, start: float) -> float:
        now, last = start, None
        up = 2 * math.atan(math.tan(math.radians(ACROSS_DEG) / 2) * SIZE[1] / SIZE[0])
        for at, turn in route(self.rng):
            now += 0.8
            self.frames += 1
            color, depth, geoms = self.flat.shoot(at, turn)
            if last is not None:
                move = last[1] @ (at - last[0])
                spin = np.degrees(cv2.Rodrigues(last[1] @ turn.T)[0].ravel())
                far, wide = float(np.linalg.norm(move)), float(np.linalg.norm(spin))
                sd, sd_deg = 0.01 + 0.05 * far, 0.3 + 0.03 * wide
                self.finder.step(move + self.rng.normal(0, sd, 3),
                                 spin + self.rng.normal(0, sd_deg, 3), sd, sd_deg)
            last = (at, turn)
            seen, truth = look(self.flat, at, turn, depth, geoms, self.rng)
            told = self.finder.see(color, seen, now)
            if told["status"] == "lost":
                self.lost += 1
                continue
            camera = told["camera"]
            off = float(np.linalg.norm(np.array(camera["position"]) - at))
            tilt = math.degrees(math.acos(min(1.0, float(np.array(camera["forward"]) @ turn[2]))))
            self.errors.setdefault(told["by"], []).append((off, tilt, camera["sd_m"]))
            view = {"fov_deg": [ACROSS_DEG, math.degrees(up)], "far_m": 4.5, "min_deg": 1.8,
                    "finds": FINDS, "hit_rate": 0.75}
            if self.depth:
                view["depth_m"] = _coarse(depth)
            made = self.memory.observe(time=now, camera=camera, view=view, seen=seen)
            self._judge(made, truth)
        return now

    def _judge(self, made: dict[str, Any], truth: list[int | None]) -> None:
        for one, body in zip(made["seen"], truth, strict=True):
            past = [b for b in self.owner.get(one["id"], []) if b is not None]
            if body is not None and past:
                if body == max(set(past), key=past.count):
                    self.right += 1
                else:
                    self.wrong += 1
                    self.twins += _twins(self.flat.bodies[body], self.flat.bodies[
                        max(set(past), key=past.count)])
            self.owner.setdefault(one["id"], []).append(body)
        for event in made["events"]:
            if event["what"] == "moved" and event.get("was_called"):
                self.owner.setdefault(event["id"], []).extend(
                    self.owner.pop(event["was_called"], []))
            if event["what"] == "new" and event.get("was_taken_for"):
                past = self.owner.get(event["was_taken_for"], [])
                last = next((b for b in reversed(past) if b is not None), None)
                self.owner[event["id"]] = [last] * 3
                self.owner[event["was_taken_for"]] = [b for b in past if b != last]
        for key in made["gone"]:
            self.gone += 1
            body = self.body(key)
            spot = next(e["from"] for e in made["events"]
                        if e["what"] == "gone" and e["id"] == key)
            if body and not body.hidden and np.linalg.norm(body.at - spot) < 0.3:
                self.false_gone += 1

    def body(self, key: str) -> Body | None:
        past = [b for b in self.owner.get(key, []) if b is not None]
        return self.flat.bodies[max(set(past), key=past.count)] if past else None


def _twins(one: Body, two: Body) -> bool:
    """Whether nothing but their place tells two things apart."""
    return one is not two and one.kind == two.kind and max(
        abs(a - b) for a, b in zip(one.tone, two.tone, strict=True)) < 10


def _figures(rows: list[tuple[float, float, float]]) -> dict[str, float]:
    off, tilt, sd = (np.array(v) for v in zip(*rows, strict=True))
    return {"pictures": len(rows), "median_cm": round(100 * float(np.median(off)), 1),
            "p95_cm": round(100 * float(np.quantile(off, 0.95)), 1),
            "worst_cm": round(100 * float(off.max()), 1),
            "median_deg": round(float(np.median(tilt)), 2),
            "within_3_sd": round(float((off < 3 * sd * math.sqrt(3)).mean()), 3)}


def run(seed: int, depth: bool = True, hours: float = 3.0) -> dict[str, Any]:
    """One trial: a walk, ten moves, and a second walk."""
    flat = Flat(seed)
    place = flat.place()
    memory = Memory(place, now=START)
    lens = Lens.of(SIZE, ACROSS_DEG)
    walker = Walker(flat, memory, Finder(place, lens, memory), seed + 1000, depth)
    end = walker.walk(START)
    known = {b.id for b in flat.bodies if any(walker.body(t["id"]) is b for t in memory.all(end)
                                              if t["status"] == "seen")}
    first = _placed(walker, end)
    chosen = [i for i in flat.move()]
    before = memory.all(end + hours * 3600)
    sure_before = {walker.body(t["id"]).id: t["certainty"] for t in before
                   if walker.body(t["id"]) and t["status"] in ("seen", "not seen lately")}
    walker.finder.lose()
    end = walker.walk(end + hours * 3600)
    after = _placed(walker, end)
    noticed, confident, hidden_ok, twins, said, wrong = 0, 0, 0, 0, 0, []
    for i in chosen:
        body = flat.bodies[i]
        mine = [t for t in memory.all(end) if walker.body(t["id"]) is body]
        stale = [t for t in mine if t["position"] and t["certainty"] >= 0.5
                 and (body.hidden or math.dist(t["position"], body.at) > 0.3)]
        # Two chairs that look the same cannot be told apart. The record is then of the other one.
        other = [t for t in stale if any(
            _twins(body, b) and not b.hidden and math.dist(t["position"], b.at) < 0.3
            for b in flat.bodies)]
        twins += bool(other)
        said += bool(other) and all(t.get("may_be_swapped_with") for t in other)
        stale = [t for t in stale if t not in other]
        confident += bool(stale)
        wrong += [{"kind": body.kind, "hidden": body.hidden, "on": t["on"], "is_on": body.on,
                   "off_m": round(math.dist(t["position"], body.at), 2), "id": t["id"],
                   "certainty": t["certainty"], "age_s": t["age_s"],
                   "looks": t.get("looked_and_missed", 0), "at": t["position"],
                   "size": t["size"],
                   "is_at": [round(float(v), 2) for v in body.at],
                   "others": [(o["id"], o["status"]) for o in mine if o is not t]}
                  for t in stale]
        if body.hidden:
            hidden_ok += not stale
        else:
            noticed += any(t["position"] and math.dist(t["position"], body.at) < 0.3 and (
                t["moves"]) for t in mine) and i in known
    flagged = [t for t in memory.all(end) if t.get("may_be_swapped_with")]
    seen_moved = [i for i in chosen if not flat.bodies[i].hidden and i in known]
    flat.close()
    return {"seed": seed, "things": len(flat.bodies), "known_after_first_walk": len(known),
            "first": first, "after": after, "moved": len(chosen),
            "moved_and_known_and_in_sight": len(seen_moved), "noticed": noticed,
            "taken_out_of_sight": HIDDEN, "of_these_not_confidently_wrong": hidden_ok,
            "confidently_wrong_after": confident, "a_twin_taken_for_it": twins,
            "of_these_said_to_be_uncertain": said, "said_to_be_uncertain_in_all": len(flagged),
            "wrong": wrong,
            "matches": walker.right + walker.wrong, "wrong_matches": walker.wrong,
            "of_these_between_twins": walker.twins, "gone": walker.gone,
            "gone_wrong": walker.false_gone,
            "certainty_when_moved": sorted(round(sure_before[i], 2) for i in chosen
                                           if i in sure_before),
            "pictures": walker.frames, "lost": walker.lost, "camera": walker.errors}


def _placed(walker: Walker, now: float) -> dict[str, Any]:
    offs, owners, ghosts, far = [], [], 0, 0
    for thing in walker.memory.all(now):
        if thing["status"] != "seen" or thing["source"] == "scan":
            continue
        body = walker.body(thing["id"])
        if body is None or body.hidden:
            ghosts += body is None
            continue
        off = math.dist(thing["position"], body.at)
        owners.append(body.id)
        if off < 0.3:
            offs.append(off)
        elif thing["certainty"] >= 0.5:
            far += 1
    return {"duplicates": len(owners) - len(set(owners)), "not_real": ghosts, "errors_m": offs,
            "sure_but_over_30_cm_off": far}


def without_sheets(seed: int) -> dict[str, Any]:
    """The same flat with its sheets taken down after the first walk. The camera then has only
    the furniture and things that it knows, and its own steps."""
    flat = Flat(seed)
    place = flat.place()
    memory = Memory(place, now=START)
    lens = Lens.of(SIZE, ACROSS_DEG)
    walker = Walker(flat, memory, Finder(place, lens, memory), seed + 2000, True)
    end = walker.walk(START)
    flat.shown = False
    flat._build()
    out: dict[str, Any] = {"seed": seed}
    for name, cold in (("following", False), ("from_nothing", True)):
        rng, finder, last = np.random.default_rng(seed + 3000), Finder(place, lens, memory), None
        errors, missing, now = [], 0, end + 600
        frames = route(rng)
        if not cold:
            # It starts where it last saw a sheet.
            from .locate import Pose
            finder.pose = Pose(frames[0][0] + rng.normal(0, 0.01, 3), frames[0][1],
                               np.diag([0.01 ** 2] * 3 + [0.005 ** 2] * 3))
        for at, turn in frames:
            color, depth, geoms = flat.shoot(at, turn)
            if cold:
                finder.lose()
            elif last is not None:
                move = last[1] @ (at - last[0])
                spin = np.degrees(cv2.Rodrigues(last[1] @ turn.T)[0].ravel())
                sd = 0.01 + 0.05 * float(np.linalg.norm(move))
                sd_deg = 0.3 + 0.03 * float(np.linalg.norm(spin))
                finder.step(move + rng.normal(0, sd, 3), spin + rng.normal(0, sd_deg, 3), sd,
                            sd_deg)
            last = (at, turn)
            seen, _ = look(flat, at, turn, depth, geoms, rng)
            told = finder.see(color, seen, now)
            if told["status"] == "lost":
                missing += 1
                continue
            camera = told["camera"]
            errors.append((float(np.linalg.norm(np.array(camera["position"]) - at)), math.degrees(
                math.acos(min(1.0, float(np.array(camera["forward"]) @ turn[2])))),
                camera["sd_m"]))
        out[name] = {"lost": missing, "pictures": len(frames), "errors": errors}
    flat.close()
    return out


def total(rows: list[dict[str, Any]], bare: list[dict[str, Any]]) -> dict[str, Any]:
    """The figures of several trials together."""
    def add(key: str) -> int:
        return sum(row[key] for row in rows)

    errors = [e for row in rows for e in row["after"]["errors_m"]]
    camera: dict[str, list] = {}
    for row in rows:
        for by, more in row["camera"].items():
            camera.setdefault(by, []).extend(more)
    out = {
        "simulated": True, "trials": len(rows), "things_in_each": len(LOOSE),
        **{key: add(key) for key in (
            "known_after_first_walk", "moved", "moved_and_known_and_in_sight", "noticed",
            "taken_out_of_sight", "of_these_not_confidently_wrong", "confidently_wrong_after",
            "a_twin_taken_for_it", "of_these_said_to_be_uncertain",
            "said_to_be_uncertain_in_all", "matches", "wrong_matches",
            "of_these_between_twins", "gone", "gone_wrong", "pictures", "lost")},
        "duplicates_after": sum(row["after"]["duplicates"] for row in rows),
        "not_real_after": sum(row["after"]["not_real"] for row in rows),
        "sure_but_over_30_cm_off": sum(row["after"]["sure_but_over_30_cm_off"] for row in rows),
        "position_error_cm": {"median": round(100 * float(np.median(errors)), 1),
                              "p95": round(100 * float(np.quantile(errors, 0.95)), 1)},
        "camera_with_sheets_in_the_flat": {by: _figures(more) for by, more in camera.items()}}
    for name in ("following", "from_nothing") if bare else ():
        more = [tuple(e) for row in bare for e in row[name]["errors"]]
        out[f"camera_without_sheets_{name}"] = {
            "pictures": sum(row[name]["pictures"] for row in bare),
            "lost": sum(row[name]["lost"] for row in bare),
            "found": _figures(more) if more else None}
    return out


def main(trials: int = 5, depth: bool = True) -> dict[str, Any]:
    rows = []
    for seed in range(trials):
        rows.append(run(seed, depth))
        row = {k: v for k, v in rows[-1].items() if k not in ("camera", "first", "after")}
        print(json.dumps(row), flush=True)
    return total(rows, [without_sheets(seed) for seed in range(trials)])


__all__ = ["Flat", "main", "run", "total", "without_sheets"]
