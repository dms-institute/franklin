"""A made-up room in which every object is a recipe.

Nothing here comes from a real home, a scan or a downloaded model. Lengths are
metres, z is up, x runs along the window wall and y towards the window.
"""

from __future__ import annotations

import json
import math
from typing import Any

import numpy as np

from physical_agent.hardware import implicit as sdf
from physical_agent.hardware.implicit import Field

SEED = 20261221
SIZE = (4.8, 4.0, 2.6)
WINDOW = (1.45, 3.25, 0.85, 2.2)  # x from, x to, z from, z to, in the y = 4 wall
DOOR = (0.55, 1.41, 2.05)  # y from, y to, height, in the x = 0 wall
TABLE = (2.35, 1.75)
TABLE_TOP = 0.75
CABINET = (4.545, 2.55)  # middle; its front faces -x
CABINET_SIZE = (0.47, 0.96, 0.78)
DRAWER_HANDLE = (4.545 - 0.235 - 0.022 - 0.038, 2.55, 0.655)
ROBOT = (3.66, 2.12, 0.50)  # the first joint, on top of its stand
MUG = (4.43, 2.30, 0.78)
BALL_RADIUS = 0.033
TAU = 2 * math.pi

Part = dict[str, Any]


def paint(kind: str, colour: str, rough: float = 0.6, **more: Any) -> dict[str, Any]:
    return {"kind": kind, "colour": colour, "rough": rough, **more}


OAK = paint("wood", "#b98a58", 0.42, dark="#8a5c33", scale=1.0)
WALNUT = paint("wood", "#7d5233", 0.36, dark="#4b2d1a", scale=1.0)
PLASTER = paint("plain", "#e9e3d6", 0.93)
TRIM = paint("plain", "#efebe2", 0.45)
SAGE = paint("plain", "#7f8f7a", 0.42)
STEEL = paint("metal", "#b9b6b0", 0.28)
BRASS = paint("metal", "#c39a52", 0.26)
SHELL = paint("plain", "#e6e7e6", 0.32)
JOINT = paint("plain", "#2b2f33", 0.42)
RUBBER = paint("plain", "#1f2123", 0.8)


def part(name: str, field: Field, material: dict[str, Any]) -> Part:
    return {"id": name, "recipe": field.recipe, "material": material}


def field_of(parts: list[Part]) -> Field:
    """One field for the whole object, as contact sees it."""

    fields = [sdf.from_recipe(p["recipe"]) for p in parts if not p.get("look_only")]
    return fields[0] if len(fields) == 1 else sdf.union(*fields)


def at(field: Field, x: float, y: float, z: float) -> Field:
    return sdf.translate(field, (x, y, z))


def rounded_cylinder(radius: float, height: float, edge: float, axis: str = "z") -> Field:
    return sdf.offset(sdf.cylinder(radius - edge, height - 2 * edge, axis=axis), edge)


def scattered(
    rng: np.random.Generator,
    count: int,
    height: float,
    short: float,
    long: float,
    across: tuple[int, int] = (0, 1),
) -> list[tuple[float, ...]]:
    """Waves in every direction: irregular, with no repeat the eye can find."""

    out = []
    for i in range(count):
        length = short * (long / short) ** ((i + 0.5) / count)
        turn, phase = rng.uniform(0, math.pi), rng.uniform(0, TAU)
        k = [0.0, 0.0, 0.0]
        k[across[0]], k[across[1]] = TAU / length * math.cos(turn), TAU / length * math.sin(turn)
        # Smaller waves are lower, so every size is about equally steep.
        out.append((height * length / long / math.sqrt(count), *k, phase))
    return out


def weave(pitch: float, height: float, across: tuple[int, int] = (0, 1)) -> list[tuple[float, ...]]:
    k = TAU / pitch
    a, b = [0.0] * 3, [0.0] * 3
    a[across[0]], a[across[1]], b[across[0]], b[across[1]] = k, k, k, -k
    return [(height / 2, *a, 0.0), (height / 2, *b, math.pi / 2)]


# --------------------------------------------------------------------- #
# the room itself
# --------------------------------------------------------------------- #


def shell(rng: np.random.Generator) -> list[Part]:
    x, y, z = SIZE
    t = 0.14
    uneven = scattered(rng, 5, 0.0011, 0.05, 0.5)
    lie = lambda across: scattered(rng, 5, 0.0011, 0.05, 0.5, across)  # noqa: E731
    wx0, wx1, wz0, wz1 = WINDOW
    window = sdf.box((wx1 - wx0, 1.0, wz1 - wz0), ((wx0 + wx1) / 2, y, (wz0 + wz1) / 2))
    opening = sdf.box(
        (1.0, DOOR[1] - DOOR[0], DOOR[2] + 0.4), (0, (DOOR[0] + DOOR[1]) / 2, DOOR[2] / 2 - 0.2)
    )
    parts = [
        part(
            "floor",
            sdf.box((x + 2 * t, y + 2 * t, 0.1), (x / 2, y / 2, -0.05)),
            paint("planks", "#b58a5c", 0.38, dark="#7f5530", scale=1.0),
        ),
        part(
            "ceiling",
            sdf.waves(sdf.box((x, y, 0.1), (x / 2, y / 2, z + 0.05)), uneven),
            paint("plain", "#f3f0e8", 0.95),
        ),
        part(
            "wall south",
            sdf.waves(sdf.box((x + 2 * t, t, z), (x / 2, -t / 2, z / 2)), lie((0, 2))),
            PLASTER,
        ),
        part(
            "wall east",
            sdf.waves(sdf.box((t, y, z), (x + t / 2, y / 2, z / 2)), lie((1, 2))),
            PLASTER,
        ),
        part(
            "wall north",
            sdf.difference(
                sdf.waves(sdf.box((x + 2 * t, t, z), (x / 2, y + t / 2, z / 2)), lie((0, 2))),
                window,
            ),
            PLASTER,
        ),
        part(
            "wall west",
            sdf.difference(
                sdf.waves(sdf.box((t, y, z), (-t / 2, y / 2, z / 2)), lie((1, 2))), opening
            ),
            PLASTER,
        ),
    ]
    # Skirting: a board with an eased top, stopped at the door.
    board = lambda sx, sy, cx, cy: sdf.rounded_box((sx, sy, 0.12), 0.006, (cx, cy, 0.055))  # noqa: E731
    parts.append(
        part(
            "skirting",
            sdf.union(
                board(x, 0.018, x / 2, 0.009),
                board(x, 0.018, x / 2, y - 0.009),
                board(0.018, y, x - 0.009, y / 2),
                board(0.018, DOOR[0] - 0.08, 0.009, (DOOR[0] - 0.08) / 2),
                board(0.018, y - DOOR[1] - 0.08, 0.009, (y + DOOR[1] + 0.08) / 2),
            ),
            TRIM,
        )
    )
    case = lambda size, c: sdf.rounded_box(size, 0.005, c)  # noqa: E731
    parts.append(
        part(
            "door frame",
            sdf.union(
                case((0.022, 0.07, DOOR[2] + 0.07), (0.009, DOOR[0] - 0.035, DOOR[2] / 2 + 0.035)),
                case((0.022, 0.07, DOOR[2] + 0.07), (0.009, DOOR[1] + 0.035, DOOR[2] / 2 + 0.035)),
                case((0.024, DOOR[1] - DOOR[0], 0.07), (0.009, sum(DOOR[:2]) / 2, DOOR[2] + 0.035)),
            ),
            TRIM,
        )
    )
    # The window: frame, middle post, cross bars, and a sill with a rounded nose.
    cx, cz, w, h = (wx0 + wx1) / 2, (wz0 + wz1) / 2, wx1 - wx0, wz1 - wz0
    yy = y + 0.07
    bar = lambda size, c: sdf.rounded_box(size, 0.008, c)  # noqa: E731
    parts.append(
        part(
            "window frame",
            sdf.union(
                bar((0.055, 0.06, h), (wx0 + 0.0275, yy, cz)),
                bar((0.055, 0.06, h), (wx1 - 0.0275, yy, cz)),
                bar((w, 0.058, 0.055), (cx, yy, wz0 + 0.0275)),
                bar((w, 0.058, 0.055), (cx, yy, wz1 - 0.0275)),
                bar((0.06, 0.056, h), (cx, yy, cz)),
                bar((w, 0.03, 0.024), (cx, yy, wz0 + h * 0.66)),
            ),
            TRIM,
        )
    )
    parts.append(
        part(
            "window sill",
            sdf.rounded_box((w + 0.12, 0.2, 0.03), 0.012, (cx, y - 0.02, wz0 - 0.014)),
            TRIM,
        )
    )
    return parts


def door() -> list[Part]:
    """Hinged at the origin along z; the leaf runs along +y."""

    width, height, thick = DOOR[1] - DOOR[0] - 0.006, DOOR[2] - 0.008, 0.04
    leaf = sdf.rounded_box((thick, width, height), 0.003, (0, width / 2, height / 2 + 0.004))
    cuts, raised = [], []
    for cy in (width * 0.29, width * 0.71):
        for low, high in ((0.24, 0.92), (1.08, 1.88)):
            size = (width * 0.30, high - low)
            for side in (-1, 1):
                cuts.append(
                    sdf.rounded_box(
                        (0.026, size[0], size[1]), 0.006, (side * thick / 2, cy, (low + high) / 2)
                    )
                )
                raised.append(
                    sdf.rounded_box(
                        (0.012, size[0] - 0.07, size[1] - 0.07),
                        0.005,
                        (side * (thick / 2 - 0.009), cy, (low + high) / 2),
                    )
                )
    body = sdf.difference(leaf, *cuts)
    lever = []
    for side in (-1, 1):
        x = side * (thick / 2)
        y = width - 0.065
        lever += [
            rounded_cylinder(0.026, 0.012, 0.004, "x"),
            sdf.loft([(0, 0, 0), (side * 0.045, 0, 0)], [0.009, 0.009]),
            sdf.loft(
                [(side * 0.045, 0, 0), (side * 0.05, -0.05, 0.001), (side * 0.047, -0.115, -0.002)],
                [0.010, 0.009, 0.008],
                0.008,
            ),
        ]
        lever[-3:] = [at(f, x, y, 1.0) for f in lever[-3:]]
    return [part("leaf", sdf.union(body, *raised), TRIM), part("handle", sdf.union(*lever), BRASS)]


# --------------------------------------------------------------------- #
# furniture
# --------------------------------------------------------------------- #


def table(holes: list[dict[str, Any]] | None = None) -> list[Part]:
    """Origin on the floor under the middle. ``holes`` are cut from the top."""

    size = (1.30, 0.78, 0.032)
    top = sdf.rounded_box(size, 0.007, (0, 0, TABLE_TOP - size[2] / 2))
    cutters = [sdf.cylinder(h["radius_m"], 0.2, (h["x"], h["y"], TABLE_TOP)) for h in holes or []]
    legs = []
    leg = sdf.taper(sdf.offset(sdf.cylinder(0.021, 0.700), 0.004), "z", 0.62, 1.0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            splay = sdf.rotate(sdf.rotate(leg, "x", sy * 0.09), "y", -sx * 0.09)
            legs.append(at(splay, sx * 0.545, sy * 0.292, 0.359))
    rail = lambda s, c: sdf.rounded_box(s, 0.004, c)  # noqa: E731
    z = TABLE_TOP - 0.064
    apron = sdf.union(
        rail((1.02, 0.02, 0.064), (0, 0.262, z)),
        rail((1.02, 0.02, 0.064), (0, -0.262, z)),
        rail((0.02, 0.51, 0.064), (0.515, 0, z)),
        rail((0.02, 0.51, 0.064), (-0.515, 0, z)),
    )
    return [
        part("top", sdf.difference(top, *cutters) if cutters else top, WALNUT),
        part("legs", sdf.union(*legs), dict(WALNUT, along="z")),
        part("apron", apron, WALNUT),
    ]


def cabinet() -> list[Part]:
    """Origin on the floor under the middle; the front faces -x."""

    dx, dy, dz = CABINET_SIZE
    body = sdf.difference(
        sdf.rounded_box((dx, dy, dz - 0.12 - 0.028), 0.004, (0, 0, 0.12 + (dz - 0.148) / 2)),
        sdf.box((dx, dy - 0.04, 0.192), (-0.02, 0, 0.655)),
    )
    fronts, bars = [], []
    for z in (0.455, 0.245):
        fronts.append(at(_front(0.196), -dx / 2, 0, z))
        bars.append(at(_bar(), -dx / 2 - 0.022, 0, z + 0.0))
    legs = [
        at(
            sdf.taper(sdf.offset(sdf.cylinder(0.016, 0.12), 0.003), "z", 0.65, 1.0),
            sx * (dx / 2 - 0.05),
            sy * (dy / 2 - 0.07),
            0.064,
        )
        for sx in (-1, 1)
        for sy in (-1, 1)
    ]
    return [
        part("carcass", sdf.union(body, *fronts), SAGE),
        part(
            "top",
            sdf.rounded_box((dx + 0.03, dy + 0.03, 0.028), 0.006, (-0.005, 0, dz - 0.014)),
            dict(OAK, along="y"),
        ),
        part("legs", sdf.union(*legs), dict(OAK, along="z")),
        part("handles", sdf.union(*bars), BRASS),
    ]


def _front(height: float) -> Field:
    return sdf.difference(
        sdf.rounded_box((0.022, CABINET_SIZE[1] - 0.008, height), 0.004, (-0.011, 0, 0)),
        sdf.rounded_box((0.012, CABINET_SIZE[1] - 0.10, height - 0.09), 0.003, (-0.022, 0, 0)),
    )


def _bar() -> Field:
    """A bar to pull on. Its middle is 38 mm in front of the drawer face."""

    return sdf.union(
        sdf.capsule((-0.038, -0.085, 0), (-0.038, 0.085, 0), 0.0065),
        sdf.capsule((-0.036, -0.066, 0), (0.010, -0.066, 0), 0.005),
        sdf.capsule((-0.036, 0.066, 0), (0.010, 0.066, 0), 0.005),
    )


def drawer() -> list[Part]:
    """Closed when its origin is at the cabinet's front face, at mid-drawer height."""

    depth, width = 0.40, CABINET_SIZE[1] - 0.06
    box = sdf.difference(
        sdf.box((depth, width, 0.13), (depth / 2, 0, -0.012)),
        sdf.box((depth - 0.024, width - 0.024, 0.13), (depth / 2, 0, 0.0)),
    )
    return [
        part("box", box, dict(OAK, along="x")),
        part("front", _front(0.190), SAGE),
        part("handle", at(_bar(), -0.022, 0, 0), BRASS),
    ]


def armchair(rng: np.random.Generator) -> tuple[list[Part], list[Part]]:
    """Faces -y. Returns the chair and the blanket hung over its arm."""

    cloth = paint("fabric", "#a5603f", 0.95, sheen=0.35)
    thread = weave(0.0032, 0.0005)
    w, d = 0.86, 0.80
    arm = sdf.rounded_box((0.15, d, 0.40), 0.055)
    left, right = at(arm, -w / 2 + 0.075, 0, 0.40), at(arm, w / 2 - 0.075, 0, 0.40)

    def puff(sx: float, sy: float, a: float) -> list[tuple[float, ...]]:
        return [
            (a / 2, math.pi / sx, math.pi / sy, 0, math.pi / 2),
            (a / 2, math.pi / sx, -math.pi / sy, 0, math.pi / 2),
        ]

    seat = sdf.waves(
        sdf.rounded_box((0.555, 0.62, 0.15), 0.05, (0, 0, 0)),
        puff(0.58, 0.65, 0.022) + scattered(rng, 4, 0.004, 0.10, 0.4) + thread,
    )
    back = sdf.waves(
        sdf.rounded_box((0.555, 0.52, 0.17), 0.065),
        puff(0.6, 0.55, 0.026) + scattered(rng, 4, 0.004, 0.10, 0.4) + thread,
    )
    back = at(sdf.rotate(back, "x", math.radians(-79)), 0, 0.245, 0.70)
    frame = sdf.waves(sdf.rounded_box((0.60, d - 0.04, 0.14), 0.02, (0, 0, 0.27)), thread)
    rear = at(
        sdf.rotate(sdf.rounded_box((0.60, 0.10, 0.62), 0.045), "x", math.radians(-9)),
        0,
        0.345,
        0.56,
    )
    chair = [
        part(
            "arms",
            sdf.union(
                *(
                    sdf.waves(
                        f,
                        scattered(rng, 4, 0.003, 0.1, 0.5, (1, 2)) + weave(0.0032, 0.0005, (1, 2)),
                    )
                    for f in (left, right)
                )
            ),
            cloth,
        ),
        part("seat", at(seat, 0, -0.06, 0.405), cloth),
        part("back", back, cloth),
        part("frame", sdf.union(frame, rear), cloth),
    ]
    leg = sdf.taper(sdf.offset(sdf.cylinder(0.017, 0.18), 0.003), "z", 0.6, 1.0)
    chair.append(
        part(
            "legs",
            sdf.union(*(at(leg, sx * 0.35, sy * 0.32, 0.105) for sx in (-1, 1) for sy in (-1, 1))),
            dict(OAK, along="z"),
        )
    )
    # A blanket hugs the arm because it *is* the arm, moved out and hollowed.
    region = sdf.box((0.40, 0.42, 0.60), (w / 2 - 0.075, -0.10, 0.50))
    drape = sdf.intersection(sdf.shell(sdf.offset(right, 0.013), 0.011), region)
    folds = [
        (0.0045, 0, TAU / 0.14, 2.0, 0.4),
        (0.003, 0, TAU / 0.083, -4.0, 1.9),
        (0.0018, 3.0, TAU / 0.051, 5.0, 3.1),
    ]
    rib = [
        (0.0011, 0, TAU / 0.011, 0, 0.0),
        (0.0007, 0, 0, TAU / 0.007, 0.0),
        (0.0007, TAU / 0.007, 0, 0, 0.0),
    ]
    fringe = [
        at(
            sdf.repeat(
                sdf.capsule((0, 0, 0.02), (0, 0, -0.03), 0.0022), (0, 0.0105, 0), (1, 39, 1)
            ),
            x,
            -0.10,
            0.188,
        )
        for x in (w / 2 + 0.013, w / 2 - 0.163)
    ]
    wool = paint("stripes", "#e8e0cd", 0.97, second="#4d6a78", sheen=0.5, scale=1.0)
    blanket = [
        part("blanket", sdf.waves(drape, folds + rib), wool),
        part("fringe", sdf.union(*fringe[:1]), paint("fabric", "#e8e0cd", 0.97, sheen=0.5)),
    ]
    # A thrown cushion: two shallow domes meeting at a seam.
    dome = 0.42
    pillow = sdf.smooth_intersection(
        sdf.sphere(dome, (0, 0, -dome + 0.075)),
        sdf.sphere(dome, (0, 0, dome - 0.075)),
        blend_m=0.012,
    )
    pillow = sdf.smooth_intersection(pillow, sdf.rounded_box((0.40, 0.40, 0.3), 0.06), blend_m=0.02)
    pillow = sdf.waves(pillow, scattered(rng, 5, 0.006, 0.07, 0.3) + weave(0.0042, 0.0007))
    chair.append(
        part(
            "cushion",
            at(
                sdf.rotate(sdf.rotate(pillow, "z", 0.5), "x", math.radians(-68)), -0.07, 0.07, 0.655
            ),
            paint("fabric", "#d8b25a", 0.95, sheen=0.4),
        )
    )
    return chair, blanket


def carpet(rng: np.random.Generator) -> list[Part]:
    size = (2.30, 1.60)
    k = TAU / 0.0085
    pile = [(0.0013, k, 0, 0, 0.0), (0.0013, 0, k, 0, 0.0)] + scattered(rng, 7, 0.0022, 0.018, 0.22)
    body = sdf.waves(sdf.rounded_box((*size, 0.016), 0.007, (0, 0, 0.008)), pile)
    knot = sdf.loft(
        [(0, 0, 0.006), (0.030, 0.0, 0.0045), (0.062, 0.002, 0.003)], [0.0036, 0.0028, 0.0024]
    )
    rows = [
        at(sdf.repeat(k_, (0, 0.0133, 0), (1, 119, 1)), sx * size[0] / 2, 0, 0)
        for sx, k_ in ((1, knot), (-1, sdf.rotate(knot, "z", math.pi)))
    ]
    return [
        part(
            "pile",
            body,
            paint(
                "rug",
                "#d9cdb4",
                0.98,
                second="#8f4a35",
                third="#3d4f5c",
                sheen=0.55,
                size=list(size),
            ),
        ),
        part("fringe", sdf.union(*rows), paint("fabric", "#e2d8c2", 0.97, sheen=0.4)),
    ]


def curtains() -> list[Part]:
    """Folds are a flat sheet bent by sines; the drift of their phases is only a picture of air."""

    height, out = 2.32, []
    for side, x in ((-1, WINDOW[0] - 0.14), (1, WINDOW[1] + 0.14)):
        width = 0.62
        sheet = sdf.rounded_box((width, 0.0044, height), 0.002, (0, 0, height / 2 + 0.03))
        k = TAU / 0.124
        folds = [
            (0, 0.030, 0, k, 0, 0.10 * side, 0.4 + side),
            (0, 0.010, 0, k * 1.93, 0, -0.35, 1.0),
            (0, 0.012, 0, k * 0.43, 0, 0.8, 2.0),
            (0.012, 0, 0, 0, 0, 1.9, 0.5 * side),
        ]
        cloth = sdf.warp(sheet, folds, rates=[0.35, -0.23, 0.5, 0.3])
        cloth = sdf.waves(cloth, weave(0.0024, 0.00035, (0, 2)))
        out.append(at(cloth, x, SIZE[1] - 0.165, 0))
    rail = sdf.capsule(
        (WINDOW[0] - 0.52, SIZE[1] - 0.165, 2.375),
        (WINDOW[1] + 0.52, SIZE[1] - 0.165, 2.375),
        0.011,
    )
    ends = [
        sdf.sphere(0.022, (x, SIZE[1] - 0.165, 2.375)) for x in (WINDOW[0] - 0.53, WINDOW[1] + 0.53)
    ]
    return [
        part("cloth", sdf.union(*out), paint("fabric", "#cfd3cd", 0.95, sheen=0.25, through=0.45)),
        part("rail", sdf.union(rail, *ends), BRASS),
    ]


def plant(rng: np.random.Generator) -> list[Part]:
    """One leaf shape, bent by sines and set out twenty-odd times round three stems."""

    pot = sdf.taper(sdf.offset(sdf.cylinder(0.145, 0.27), 0.006), "z", 0.74, 1.0)
    hollow = sdf.taper(sdf.cylinder(0.132, 0.30, (0, 0, 0.05)), "z", 0.80, 1.0)
    pot = sdf.waves(sdf.difference(pot, hollow), [(0.0012, 0, 0, TAU / 0.0125, 0.0)])
    soil = sdf.waves(
        sdf.cylinder(0.130, 0.19, (0, 0, -0.01)), scattered(rng, 9, 0.022, 0.012, 0.09)
    )
    leaves, stems = [], []

    def leaf(length: float, width: float, droop: float) -> Field:
        radius = (length * length / 4 + width * width / 4) / width
        off = radius - width / 2
        flat = sdf.intersection(
            sdf.cylinder(radius, 0.0018, (0, off, 0)), sdf.cylinder(radius, 0.0018, (0, -off, 0))
        )
        # An arch along its length, a shallow trough across it, a ripple at the edge.
        bent = sdf.warp(
            flat,
            [
                (0, 0, -droop, TAU / (length * 2.3), 0, 0, math.pi / 2),
                (0, 0, width * 0.10, 0, TAU / (width * 1.5), 0, math.pi / 2),
                (0, 0, 0.004, TAU / (length * 0.31), 0, 0, 0.6),
            ],
        )
        return sdf.translate(bent, (length / 2, 0, -droop * 0.4))

    kinds = [leaf(0.25, 0.115, 0.040), leaf(0.20, 0.095, 0.028), leaf(0.145, 0.066, 0.018)]
    for s, (lean, turn, tall) in enumerate(
        ((0.16, 0.4, 0.92), (0.26, 2.6, 0.70), (0.30, 4.6, 0.50))
    ):
        path = []
        for i in range(7):
            u = i / 6
            r = lean * u**1.5
            path.append(
                (
                    0.03 * math.cos(turn) + r * math.cos(turn + 0.3 * u),
                    0.03 * math.sin(turn) + r * math.sin(turn + 0.3 * u),
                    0.08 + tall * u,
                )
            )
        stems.append(sdf.loft(path, [0.0085, 0.008, 0.0075, 0.0065, 0.0055, 0.0045, 0.0035], 0.004))
        count = (10, 8, 6)[s]
        for i in range(count):
            u = 0.28 + 0.72 * i / (count - 1)
            j = min(int(u * 6), 5)
            v = u * 6 - j
            base = [path[j][a] + (path[j + 1][a] - path[j][a]) * v for a in range(3)]
            yaw = turn + 2.4 * i + rng.uniform(-0.3, 0.3)
            pitch = -(0.25 + 0.75 * u) + rng.uniform(-0.15, 0.15)
            size = kinds[0] if u < 0.62 else kinds[1] if u < 0.88 else kinds[2]
            stalk = 0.045 if u < 0.9 else 0.02
            hold = sdf.rotate(sdf.rotate(sdf.translate(size, (stalk, 0, 0)), "y", pitch), "z", yaw)
            leaves.append(at(hold, *base))
            tip = (
                base[0] + stalk * math.cos(pitch) * math.cos(yaw),
                base[1] + stalk * math.cos(pitch) * math.sin(yaw),
                base[2] - stalk * math.sin(pitch),
            )
            stems.append(sdf.capsule(tuple(base), tip, 0.0028))
    return [
        part("pot", at(pot, 0, 0, 0.142), paint("plain", "#c9c2b4", 0.7)),
        part("soil", at(soil, 0, 0, 0.142), paint("plain", "#3a2a1f", 1.0)),
        part("stems", at(sdf.union(*stems), 0, 0, 0.14), paint("plain", "#5d6b3a", 0.6)),
        part(
            "leaves",
            at(sdf.union(*leaves), 0, 0, 0.14),
            paint("leaf", "#3f6b39", 0.36, second="#6f9a55", through=0.35),
        ),
    ]


def mug() -> list[Part]:
    """Origin at the middle of its foot."""

    outer = sdf.offset(sdf.cylinder(0.037, 0.087), 0.004)
    cup = sdf.smooth_difference(
        at(outer, 0, 0, 0.0475),
        at(sdf.offset(sdf.cylinder(0.0325, 0.092), 0.004), 0, 0, 0.0555),
        blend_m=0.003,
    )
    ear = sdf.scale(sdf.rotate(sdf.torus(0.024, 0.0050), "x", math.pi / 2), (1.0, 1.25, 1.18))
    ear = sdf.difference(at(ear, 0.041, 0, 0.050), sdf.cylinder(0.0385, 0.2, (0, 0, 0.05)))
    foot = sdf.cylinder(0.030, 0.0015, (0, 0, 0.0))
    return [
        part(
            "mug",
            sdf.difference(sdf.smooth_union(cup, ear, blend_m=0.006), foot),
            paint("glaze", "#e9e6dd", 0.16, second="#35627a"),
        )
    ]


def ball() -> list[Part]:
    r = BALL_RADIUS
    seam = sdf.torus(r, 0.0011)
    return [
        part(
            "ball",
            sdf.difference(sdf.sphere(r), seam, sdf.rotate(seam, "x", math.pi / 2)),
            paint("plain", "#d9582b", 0.55),
        )
    ]


def lamp() -> list[Part]:
    """Hangs from the ceiling; the origin is the middle of the shade."""

    shade = sdf.difference(
        sdf.shell(sdf.sphere(0.19), 0.004), sdf.box((0.5, 0.5, 0.4), (0, 0, -0.225))
    )
    cord = sdf.capsule((0, 0, 0.19), (0, 0, SIZE[2] - 1.72), 0.0035)
    cap = at(rounded_cylinder(0.022, 0.05, 0.005), 0, 0, 0.205)
    rose = at(rounded_cylinder(0.05, 0.02, 0.006), 0, 0, SIZE[2] - 1.72 - 0.01)
    return [
        part("shade", shade, paint("plain", "#d8c9a4", 0.5)),
        part("cord", sdf.union(cord, cap, rose), JOINT),
        part("bulb", sdf.sphere(0.036, (0, 0, 0.055)), paint("glow", "#ffd9a0", 0.5, power=9.0)),
    ]


def picture() -> list[Part]:
    """On the south wall, facing +y. The painting itself is a few sines."""

    w, h = 0.90, 0.64
    frame = sdf.difference(
        sdf.rounded_box((w, 0.03, h), 0.004), sdf.box((w - 0.05, 0.05, h - 0.05), (0, 0.02, 0))
    )
    return [
        part("frame", frame, dict(OAK, along="x")),
        part(
            "painting",
            sdf.box((w - 0.05, 0.004, h - 0.05), (0, 0.001, 0)),
            paint("painting", "#e9e2d2", 0.85, size=[w, h]),
        ),
    ]


# --------------------------------------------------------------------- #
# the robot: seven moving pieces, each in its own joint's frame
# --------------------------------------------------------------------- #

#: Name, where its joint sits in the piece before it, joint axis, limits (rad or m).
JOINTS = [
    ("turn", (0, 0, 0), "z", (-2.9, 2.9)),
    ("shoulder", (0, 0, 0.14), "y", (-2.0, 2.0)),
    ("elbow", (0, 0, 0.36), "y", (-2.7, 2.7)),
    ("forearm", (0, 0, 0.20), "z", (-3.0, 3.0)),
    ("wrist", (0, 0, 0.12), "y", (-2.1, 2.1)),
    ("hand", (0, 0, 0.07), "z", (-3.1, 3.1)),
]
FINGER_OPEN = 0.050  # each finger's travel out from the middle
GRIP_POINT = 0.128  # along the hand, from the last joint to the middle of the pads


def robot_stand() -> list[Part]:
    column = sdf.smooth_union(
        rounded_cylinder(0.068, 0.50, 0.004),
        at(rounded_cylinder(0.16, 0.03, 0.008), 0, 0, -0.235),
        blend_m=0.03,
    )
    collar = rounded_cylinder(0.078, 0.03, 0.005)
    return [
        part("column", at(column, 0, 0, -0.25), paint("plain", "#42474c", 0.5)),
        part("collar", at(collar, 0, 0, -0.012), STEEL),
    ]


def robot_pieces() -> dict[str, list[Part]]:
    cyl = rounded_cylinder
    y = lambda r, h, cy, z=0.0: at(cyl(r, h, 0.007, "y"), 0, cy, z)  # noqa: E731
    out: dict[str, list[Part]] = {}
    out["turn"] = [
        part(
            "shell",
            sdf.smooth_union(
                at(cyl(0.066, 0.10, 0.006), 0, 0, 0.055), y(0.064, 0.13, 0.0, 0.14), blend_m=0.03
            ),
            SHELL,
        ),
        part("cap", y(0.050, 0.012, -0.066, 0.14), JOINT),
    ]
    o = 0.112
    out["shoulder"] = [
        part(
            "shell",
            sdf.smooth_union(
                y(0.060, 0.092, o),
                y(0.054, 0.092, o, 0.36),
                at(sdf.taper(sdf.cylinder(0.044, 0.34), "z", 1.0, 0.86), 0, o, 0.18),
                blend_m=0.024,
            ),
            SHELL,
        ),
        part(
            "caps", sdf.union(y(0.046, 0.012, o + 0.047), y(0.041, 0.012, o + 0.047, 0.36)), JOINT
        ),
    ]
    out["elbow"] = [
        part(
            "shell",
            sdf.smooth_union(
                y(0.050, 0.120, 0.004), at(cyl(0.037, 0.18, 0.004), 0, 0, 0.105), blend_m=0.022
            ),
            SHELL,
        ),
        part("cap", y(0.038, 0.012, -0.057), JOINT),
    ]
    out["forearm"] = [
        part("ring", at(cyl(0.0385, 0.014, 0.003), 0, 0, 0.004), JOINT),
        part(
            "shell",
            sdf.smooth_union(
                at(cyl(0.036, 0.09, 0.004), 0, 0, 0.055), y(0.040, 0.088, 0, 0.12), blend_m=0.018
            ),
            SHELL,
        ),
    ]
    out["wrist"] = [
        part("cap", sdf.union(y(0.031, 0.100, 0)), JOINT),
        part("shell", at(cyl(0.032, 0.05, 0.004), 0, 0, 0.045), SHELL),
    ]
    body = sdf.smooth_union(
        at(cyl(0.034, 0.02, 0.004), 0, 0, 0.012),
        sdf.rounded_box((0.052, 0.132, 0.040), 0.010, (0, 0, 0.040)),
        blend_m=0.008,
    )
    out["hand"] = [
        part("body", body, JOINT),
        part("band", at(cyl(0.0355, 0.006, 0.002), 0, 0, 0.004), BRASS),
    ]
    for name, side in (("left", 1), ("right", -1)):
        out[name] = [
            part(
                "finger",
                sdf.rounded_box((0.024, 0.012, 0.074), 0.004, (0, side * 0.0125, 0.095)),
                STEEL,
            ),
            part("pad", finger_pad(side, True), RUBBER),
        ]
    return out


def finger_pad(side: int, ribbed: bool) -> Field:
    pad = sdf.rounded_box((0.022, 0.008, 0.036), 0.002, (0, side * 0.0045, GRIP_POINT - 0.004))
    return sdf.waves(pad, [(0.0004, 0, 0, TAU / 0.004, 0.0)]) if ribbed else pad


# --------------------------------------------------------------------- #


def build(holes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The whole room as data."""

    rng = np.random.default_rng(SEED)
    chair, blanket = armchair(rng)
    objects = []

    def add(
        name: str,
        title: str,
        parts: list[Part],
        place: tuple[float, float, float] = (0, 0, 0),
        turn: float = 0.0,
        **more: Any,
    ) -> None:
        objects.append(
            {
                "id": name,
                "title": title,
                "made_of": "math shape",
                "parts": parts,
                "at": list(place),
                "turn": turn,
                **more,
            }
        )

    add("room", "Walls, floor and window", shell(rng))
    add("door", "Door", door(), (-0.045, DOOR[0] + 0.003, 0), 0.0, moves="hinge", open=1.15)
    add("carpet", "Carpet", carpet(rng), (TABLE[0], TABLE[1], 0))
    add("table", "Table", table(holes), (*TABLE, 0))
    add("cabinet", "Cabinet", cabinet(), (*CABINET, 0))
    add(
        "drawer",
        "Drawer",
        drawer(),
        (CABINET[0] - CABINET_SIZE[0] / 2, CABINET[1], 0.655),
        moves="slide",
    )
    add("armchair", "Armchair", chair, (0.92, 2.72, 0), 1.02)
    add("blanket", "Blanket", blanket, (0.92, 2.72, 0), 1.02)
    add("curtains", "Curtains", curtains(), moves="waves")
    add("plant", "Plant", plant(rng), (4.33, 3.56, 0), 2.0)
    add("lamp", "Lamp", lamp(), (*TABLE, 1.72))
    add("picture", "Picture", picture(), (2.55, 0.016, 1.52))
    add("mug", "Mug", mug(), MUG, -2.2, moves="free")
    add(
        "ball",
        "Ball",
        ball(),
        (TABLE[0] - 0.33, TABLE[1] - 0.06, TABLE_TOP + BALL_RADIUS),
        moves="free",
    )
    add("robot", "Robot arm", robot_stand(), ROBOT)
    for name, parts in robot_pieces().items():
        add("robot " + name, "Robot arm", parts, ROBOT, moves="robot")
    return {
        "schema": "franklin.shapes.room.v1",
        "seed": SEED,
        "size_m": list(SIZE),
        "window": list(WINDOW),
        "door": list(DOOR),
        "table_top_m": TABLE_TOP,
        "joints": [
            {"name": n, "at": list(p), "axis": a, "limits": list(lim)} for n, p, a, lim in JOINTS
        ],
        "lamp_at": [*TABLE, 1.775],
        "robot_at": list(ROBOT),
        "holes": holes or [],
        "sun": {"towards": [0.38, 0.72, 0.60], "colour": [1.0, 0.86, 0.68], "power": 9.0},
        "objects": objects,
    }


if __name__ == "__main__":
    print(json.dumps(build()))
