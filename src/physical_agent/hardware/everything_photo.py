"""Photographs of the Everything models, as plain data for Franklin Light.

Every shape is an exact solid (ball, tube, cone, cut box, prism), and every glow is a
formula the solver's own numbers feed. Nothing is tessellated. The floor is z = 0.
Parts use Franklin Light's object format, plus ``balls`` for many balls of one size.
"""

from __future__ import annotations

import math
import random

MATERIALS = {
    "shell": {"color": "#17191d", "rough": 0.42, "kind": 12},
    "stage": {"color": "#0b0c0f", "rough": 0.72, "kind": 12},
    "panel": {"color": "#2b2f36", "rough": 0.38, "kind": 12},
    "white": {"color": "#eef1f4", "rough": 0.42},
    "steel": {"color": "#c9ced6", "rough": 0.24, "metal": 1},
    "gold": {"color": "#e8b04a", "rough": 0.26, "metal": 1},
    "copper": {"color": "#d08a5a", "rough": 0.3, "metal": 1},
    "blue": {"color": "#1f6dff", "rough": 0.3},
    "led": {"color": "#3f8cff", "glow": 4},
    "wafer": {"color": "#22262d", "rough": 0.16, "metal": 0.6},
    "clear": {"color": "#dcebf7", "rough": 0.05, "alpha": 0.08},
    "tint": {"color": "#8fb6e8", "rough": 0.05, "alpha": 0.3},
    "carbon": {"color": "#1b1d21", "rough": 0.22},
    "hydrogen": {"color": "#f1f3f6", "rough": 0.2},
    "oxygen": {"color": "#23272e", "rough": 0.3},
    "ceramic": {"color": "#dfe3e8", "rough": 0.3},
    "ribosome": {"color": "#c3ccd8", "rough": 0.5},
    "protein": {"color": "#6b7787", "rough": 0.5},
    "dna": {"color": "#2a6df0", "rough": 0.34},
    "nucleus": {"color": "#2c4f95", "rough": 0.42, "kind": 5},
    "mito": {"color": "#59616e", "rough": 0.45, "kind": 5},
}
_WARM, _COOL = (1.5, 0.52, 0.12), (0.1, 0.36, 1.3)

# What each picture shows beyond the solved numbers, said beside it.
_HEAT = "glow drawn as steady 1/r heat spread, atoms illustrative"
DRAWN = {
    "cell": "size computed, cell contents illustrative",
    "rotor": "airframe illustrative",
    "electric": _HEAT,
    "optical": _HEAT,
    "thermal_pulse": _HEAT,
    "magnetic": _HEAT + ", dipole field lines",
    "magnetoelectric": "dipole field lines, atoms and electrodes illustrative",
    "screening": "glow is the screened potential, ions sampled from it and enlarged",
    "free_diffusion": "tracers sampled from the final spread",
    "acoustic": "wave amplitudes computed, tank and wavelength illustrative",
    "acoustic_matching_layer": "wave amplitudes computed, tank and wavelength illustrative",
    "membrane": "frame illustrative",
    "electronic": "leads illustrative",
    "rc_thermal_noise": "circuit layout illustrative",
}


def _photo(parts, *, air=None, scale=1.0, space=None):
    used = {part["mat"] for part in parts}
    return {
        "materials": {name: MATERIALS[name] for name in sorted(used)},
        "parts": parts,
        "air": air,
        "scale": scale,
        "space": space,
    }


def _r(values):
    return [_r(v) if isinstance(v, (list, tuple)) else round(v, 6) for v in values]


def _balls(mat, radius, points):
    return {"mat": mat, "balls": round(radius, 6), "at": _r([c for p in points for c in p])}


def _ball(mat, center, radius):
    return _balls(mat, radius, [center])


def _box(mat, low, high, cut=0.0):
    return {"mat": mat, "box": [_r(low), _r(high)], "cut": cut}


def _rod(mat, points, radius):
    return {"mat": mat, "rod": _r(points), "r": round(radius, 6)}


def _octagon(x, y, cut):
    return [[-x + cut, -y], [x - cut, -y], [x, -y + cut], [x, y - cut],
            [x - cut, y], [-x + cut, y], [-x, y - cut], [-x, -y + cut]]  # fmt: skip


def _stage(x, y, height=0.016):
    """A dark faceted specimen stage with one blue line."""

    return [
        {"mat": "stage", "prism": _r(_octagon(x, y, 0.024)), "z": [0, height], "cut": 0.003},
        _box("led", (-x * 0.35, -y - 0.0006, height * 0.42), (x * 0.35, -y + 0.002, height * 0.58)),
    ]


def _glow(kind, center, radius, length, hue, thickness, extra=0.0):
    return {
        "thickness": thickness,
        "core": _r([*center, radius]),
        "law": _r([kind, length, extra, 0.0]),
        "hue": list(hue),
    }


# --------------------------------------------------------------------- Bio


def _capsule(mat, half, radius, z, steps=9):
    """A closed rod along x whose ends are stacks of exact cones, so no seams show inside."""

    dome = [(math.sin(a), math.cos(a)) for a in (math.pi / 2 * i / steps for i in range(steps + 1))]
    rings = [[-half - radius * s, max(radius * c, radius * 1e-3)] for s, c in reversed(dome)]
    rings += [[half + radius * s, max(radius * c, radius * 1e-3)] for s, c in dome]
    if half < 1e-9:
        rings.pop(len(dome))
    return {"mat": mat, "loft": _r(rings), "at": [0, 0, round(z, 6)], "tip": math.pi / 2}


def _inside(rng, half, radius, z):
    while True:
        x, y, w = (
            rng.uniform(-half - radius, half + radius),
            *(rng.uniform(-radius, radius) for _ in "yz"),
        )
        if math.hypot(max(abs(x) - half, 0), y, w) < radius:
            return x, y, z + w


def _strand(rng, half, radius, z, count, step):
    """A smooth random walk held inside a rod; DNA folds much like this."""

    point, way = [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]
    out = []
    for _ in range(count):
        out.append((point[0], point[1], z + point[2]))
        way = [w + rng.gauss(0, 0.55) for w in way]
        past = math.hypot(max(abs(point[0]) - half, 0), point[1], point[2]) / radius
        away = (point[0] - max(-half, min(half, point[0])), point[1], point[2])
        way = [w - 1.6 * past**3 * a / radius for w, a in zip(way, away, strict=True)]
        size = math.hypot(*way)
        way = [w / size for w in way]
        point = [p + w * step for p, w in zip(point, way, strict=True)]
    return out


def microbe(diameter_um, length_um):
    rng = random.Random(7)
    unit = 0.12 / diameter_um
    radius, half = 0.06, max(0.0, length_um * unit / 2 - 0.06)
    z = radius + 0.028
    parts = _stage(half + radius + 0.035, radius + 0.035)
    parts.append(_capsule("clear", half, radius, z))
    parts.append(_capsule("tint", half, radius * 0.93, z))
    parts.append(_rod("dna", _strand(rng, half * 0.85, radius * 0.56, z, 560, 0.0062), 0.0017))
    volume = (half * 2 + radius * 4 / 3) / 0.2
    for mat, size, count in (("ribosome", 0.0028, 620), ("protein", 0.0016, 800)):
        points = [_inside(rng, half, radius * 0.88, z) for _ in range(int(count * volume))]
        parts.append(_balls(mat, size, points))
    for _ in range(int(110 * volume)):  # Short hairs on the outer wall.
        x, turn = rng.uniform(-half - radius * 0.7, half + radius * 0.7), rng.uniform(0, math.tau)
        over = max(abs(x) - half, 0) / radius
        ring = math.sqrt(1 - over * over)
        normal = (math.copysign(over, x), ring * math.cos(turn), ring * math.sin(turn))
        core = (max(-half, min(half, x)), 0, z)
        long = rng.uniform(1.09, 1.2)
        points = [
            [c + n * radius * k for c, n in zip(core, normal, strict=True)] for k in (1.0, long)
        ]
        parts.append(_rod("white", points, 0.0005))
    return _photo(parts, scale=8)


# -------------------------------------------------------------------- Nano


def _lattice(radius, cell, basis, size, center, layer):
    """The outer atoms of a ball cut from a crystal."""

    reach = int(radius / cell) + 1
    points = []
    for i in range(-reach, reach + 1):
        for j in range(-reach, reach + 1):
            for k in range(-reach, reach + 1):
                for a, b, c in basis:
                    p = ((i + a) * cell, (j + b) * cell, (k + c) * cell)
                    if radius - layer < math.hypot(*p) + size <= radius:
                        points.append(tuple(q + m for q, m in zip(p, center, strict=True)))
    return points


_FCC = ((0, 0, 0), (0, 0.5, 0.5), (0.5, 0, 0.5), (0.5, 0.5, 0))
_HOLES = ((0.5, 0, 0), (0, 0.5, 0))  # Half of the gaps between oxygens hold iron.


def _particle(kind, radius_m, radius, center):
    nm = radius / (radius_m * 1e9)
    if kind == "gold":
        return [
            _balls(
                "gold",
                0.144 * nm,
                _lattice(radius, 0.408 * nm, _FCC, 0.144 * nm, center, 0.30 * nm),
            )
        ]
    if kind == "magnetite":
        return [
            _balls(
                "oxygen",
                0.148 * nm,
                _lattice(radius, 0.42 * nm, _FCC, 0.148 * nm, center, 0.30 * nm),
            ),
            _balls(
                "steel",
                0.085 * nm,
                _lattice(radius, 0.42 * nm, _HOLES, 0.085 * nm, center, 0.16 * nm),
            ),
        ]
    return [
        _balls(
            "ceramic", 0.148 * nm, _lattice(radius, 0.42 * nm, _FCC, 0.148 * nm, center, 0.30 * nm)
        )
    ]


def _dipole(center, radius, inside=0.0009):
    """Field lines of a magnetized ball: r = L sin² θ, exactly."""

    parts = []
    for size in (1.45, 2.0):
        start = math.asin(math.sqrt(1 / size))
        for k in range(8):
            turn = math.tau * (k + 0.5 * (size > 1.6)) / 8
            points = []
            for i in range(25):
                polar = start + (math.pi - 2 * start) * i / 24
                r = size * radius * math.sin(polar) ** 2
                points.append((center[0] + r * math.cos(polar),
                               center[1] + r * math.sin(polar) * math.cos(turn),
                               center[2] + r * math.sin(polar) * math.sin(turn)))  # fmt: skip
            if min(p[2] for p in points) > 0.004:
                parts.append(_rod("blue" if size < 1.6 else "steel", points, inside))
    return parts


def _sphere(key, results):
    response = results.get("sphere_field_response")
    radius_m = response["radius_m"] if response else 5e-9
    radius, center = 0.07, (0, 0, 0.125)
    kind = {"optical": "gold", "thermal_pulse": "gold", "magnetic": "magnetite",
            "magnetoelectric": "magnetite"}.get(key, "ceramic")  # fmt: skip
    parts = _stage(0.15, 0.12) + _particle(kind, radius_m, radius, center)
    air = None
    space = [[-0.15, -0.12, 0.0], [0.15, 0.12, 0.24]]
    if key in ("magnetic", "magnetoelectric"):
        parts += _dipole(center, radius)
    if key == "magnetoelectric":  # The pickup electrodes that read the voltage.
        for side in (-1, 1):
            x = side * 0.115
            parts.append(_box("gold", (x - 0.012, -0.07, 0.016), (x + 0.012, 0.07, 0.021), 0.001))
    if key == "electric":
        for side in (-1, 1):
            parts.append(
                _box(
                    "panel",
                    (side * 0.125 - 0.007, -0.085, 0.016),
                    (side * 0.125 + 0.007, 0.085, 0.225),
                    0.004,
                )
            )
            parts.append(
                _box(
                    "steel",
                    (side * 0.1175 - 0.001, -0.075, 0.026),
                    (side * 0.1175 + 0.001, 0.075, 0.215),
                )
            )
    if key in ("electric", "magnetic", "optical", "thermal_pulse"):
        air = _glow(1, center, radius, 0.17, _WARM, 2.8 if key == "thermal_pulse" else 1.5)
    if key == "screening":
        debye = results["sphere_electrolyte_screening"]["debye_length_m"] / radius_m * radius
        rng = random.Random(3)
        ions = {"blue": [], "white": []}
        nm = radius / 5
        while len(ions["blue"]) < 230:
            p = [rng.uniform(-0.17, 0.17) for _ in range(3)]
            r = math.hypot(*p)
            if r < radius + 0.3 * nm or p[2] + center[2] < 0.021:
                continue
            # Counter-ions gather by the solved potential; co-ions stay away from it.
            pull = math.exp(-(r - radius) / debye) * radius / r
            if rng.random() < pull:
                ions["blue"].append([a + b for a, b in zip(p, center, strict=True)])
            elif rng.random() < 0.07 * (1 - pull):
                ions["white"].append([a + b for a, b in zip(p, center, strict=True)])
        parts += [_balls(mat, 0.2 * nm, points) for mat, points in ions.items()]
        air = _glow(2, center, radius, debye, _COOL, 2.2)
    return _photo(parts, air=air, space=space)


def _ethane(geometry):
    points = [[c * 0.05 for c in atom["position"]] for atom in geometry["atoms"]]
    lift = 0.034 - min(p[2] for p in points)
    points = [(x, y, z + lift) for x, y, z in points]
    parts = []
    for atom, point in zip(geometry["atoms"], points, strict=True):
        carbon = atom["element"] == "C"
        parts.append(_ball("carbon" if carbon else "hydrogen", point, 0.0235 if carbon else 0.0155))
    for a, b, *_ in geometry["bonds"]:
        parts.append(_rod("steel", [points[a], points[b]], 0.0052))
    return _photo(parts)


def _membrane(geometry):
    xs, ys, height = geometry["x_m"], geometry["y_m"], geometry["deflection_m"]
    unit = 0.26 / (xs[-1] - xs[0])
    z = 0.052
    mid = (xs[0] + xs[-1]) / 2, (ys[0] + ys[-1]) / 2

    def at(i, j):
        return ((xs[i] - mid[0]) * unit, (ys[j] - mid[1]) * unit, z + height[j][i] * unit * 100)

    side, count = 0.13, len(xs)
    parts = [
        _box("wafer", (-side - 0.03, -side - 0.03, 0), (side + 0.03, side + 0.03, 0.012), 0.003),
    ]
    for s in (-1, 1):
        near, far = s * (side + 0.015) - 0.015, s * (side + 0.015) + 0.015
        rails = (((near, -side - 0.03), (far, side + 0.03)), ((-side, near), (side, far)))
        for low, high in rails:
            parts.append(_box("shell", (*low, 0.012), (*high, z - 0.002), 0.002))
            parts.append(
                _box(
                    "gold",
                    (*(v + 0.003 for v in low), z - 0.002),
                    (*(v - 0.003 for v in high), z + 0.001),
                )
            )
    for i in range(0, count, 2):  # The solver's own grid lines, bent by the solved shape.
        mat = "blue" if i == (count - 1) // 2 else "steel"
        parts.append(_rod(mat, [at(i, j) for j in range(0, count, 2)], 0.0012))
        parts.append(_rod(mat, [at(j, i) for j in range(0, count, 2)], 0.0012))
    return _photo(parts)


def _diffusion(result):
    first, last = result["radial_rms_m"][0], result["radial_rms_m"][-1]
    rng = random.Random(5)
    unit = 0.085 / last
    sigma = 0.085 / math.sqrt(3)
    center = (0, 0, 0.14)
    points = []
    while len(points) < 420:
        p = [rng.gauss(0, sigma) for _ in range(3)]
        if p[2] + center[2] > 0.02:
            points.append([a + b for a, b in zip(p, center, strict=True)])
    parts = _stage(0.15, 0.12) + [
        _balls("blue", 0.0026, points[:300]),
        _balls("white", 0.0026, points[300:]),
    ]
    parts.append(_ball("led", center, max(first * unit * 0.3, 0.003)))
    return _photo(parts, air=_glow(3, center, 0, sigma, _COOL, 4),
                  space=[[-0.15, -0.12, 0.0], [0.15, 0.12, 0.26]])  # fmt: skip


def _acoustic(key, results):
    response = next(iter(results.values()))
    reflected = math.sqrt(max(response["reflected_power_fraction"], 0))
    sent = math.sqrt(response["transmitted_power_fraction"])
    layer = 0.012 if key == "acoustic_matching_layer" else 0
    parts = [_box("stage", (-0.2, -0.062, 0), (0.2, 0.062, 0.012), 0.003)]
    # Glass would hide the wave behind it, so only the edges of the two media are drawn.
    for y in (-0.046, 0.046):
        for z in (0.0135, 0.1):
            parts.append(_rod("steel", [(-0.15, y, z), (-layer, y, z)], 0.001))
            parts.append(_rod("blue", [(layer, y, z), (0.15, y, z)], 0.001))
    if layer:
        parts.append(
            _box("steel", (-layer + 0.0004, -0.047, 0.0125), (layer - 0.0004, 0.047, 0.102), 0.001)
        )
    for side, mat in ((-1, "blue"), (1, "gold")):
        x = side * 0.166
        parts.append(_box("panel", (x - 0.0155, -0.052, 0.012), (x + 0.0155, 0.052, 0.112), 0.005))
        parts.append(_box(mat, (x - 0.006, -0.053, 0.02), (x + 0.006, 0.053, 0.027)))
        parts.append(
            _box(
                "steel",
                (x - side * 0.0165 - 0.0008, -0.04, 0.018),
                (x - side * 0.0165 + 0.0008, 0.04, 0.096),
            )
        )
    air = _glow(4, (0, 0, 0.056), sent, math.tau / 0.05, _COOL, 28, reflected)
    return _photo(parts, air=air)


def _junction():
    """Two gold leads and the one level between them."""

    parts = [_box("wafer", (-0.17, -0.09, 0), (0.17, 0.09, 0.014), 0.003),
             _box("ceramic", (-0.166, -0.086, 0.014), (0.166, 0.086, 0.018))]  # fmt: skip
    for turn in (0, math.pi):
        half = [[0.014, 0.0035], [0.07, 0.03], [0.155, 0.058]]
        outline = [[x, -y] for x, y in half] + half[::-1]
        parts.append(
            {"mat": "gold", "turn": turn, "z": [0.018, 0.028], "cut": 0.0015, "prism": outline}
        )
    parts.append(_ball("led", (0, 0, 0.0265), 0.0085))
    for x in (-0.0105, 0.0105):
        parts.append(_rod("steel", [(x * 0.75, 0, 0.0255), (x * 1.5, 0, 0.0245)], 0.0011))
    return _photo(parts, air=_glow(3, (0, 0, 0.0265), 0, 0.013, _COOL, 40))


def _noise():
    """A film resistor feeding a plate capacitor, the circuit the formula describes."""

    top = 0.018
    parts = [_box("wafer", (-0.17, -0.09, 0), (0.17, 0.09, 0.014), 0.003),
             _box("ceramic", (-0.166, -0.086, 0.014), (0.166, 0.086, top)),
             _box("gold", (-0.155, -0.03, top), (-0.115, 0.03, top + 0.005), 0.001)]  # fmt: skip
    xs = [-0.105 + 0.014 * i for i in range(8)]
    for i, x in enumerate(xs):
        parts.append(_box("copper", (x - 0.0025, -0.032, top), (x + 0.0025, 0.032, top + 0.004)))
        if i:
            y = 0.0295 if i % 2 else -0.0295
            parts.append(
                _box(
                    "copper",
                    (xs[i - 1] - 0.0025, y - 0.0025, top),
                    (x + 0.0025, y + 0.0025, top + 0.004),
                )
            )
    parts.append(_box("copper", (-0.12, -0.032, top), (xs[0], -0.027, top + 0.004)))
    parts.append(_box("copper", (xs[-1], -0.032, top), (0.045, -0.027, top + 0.004)))
    parts.append(_box("gold", (0.035, -0.05, top), (0.145, 0.05, top + 0.005), 0.001))
    parts.append(_box("tint", (0.041, -0.044, top + 0.0055), (0.139, 0.044, top + 0.0175)))
    parts.append(_box("gold", (0.041, -0.044, top + 0.018), (0.139, 0.044, top + 0.023), 0.001))
    parts.append(_box("led", (0.06, -0.0447, top + 0.0195), (0.12, -0.0435, top + 0.0215)))
    return _photo(parts)


def nano(key, case):
    results = case.get("results", {})
    if key == "ethane":
        return _ethane(case["geometry"])
    if key == "membrane":
        return _membrane(case["geometry"])
    if key == "free_diffusion":
        return _diffusion(results["free_gaussian_diffusion"])
    if key.startswith("acoustic"):
        return _acoustic(key, results)
    if key == "electronic":
        return _junction()
    if key == "rc_thermal_noise":
        return _noise()
    return _sphere(key, results)


# --------------------------------------------------------------- Workflows

_CORE_LOOKS = {"iron_oxide": "oxygen", "gold": "gold", "silica": "ceramic"}


def nanobot(radius_m, cell_m, core, coated):
    """A host cell and the particles around it: the photo, and how much they are enlarged."""

    rng = random.Random(11)
    true = radius_m / cell_m * 0.2
    size = max(true, 0.0017)
    radius = 0.1
    center = (-0.035, 0, 0.13)
    look = _CORE_LOOKS.get(core, "steel")
    parts = _stage(0.19, 0.125)
    parts += [_ball("clear", center, radius), _ball("tint", center, radius * 0.965)]

    def shift(point, by=center):
        return [a + b for a, b in zip(point, by, strict=True)]

    heart = shift((-0.018, 0.008, 0.006))
    parts.append(_ball("nucleus", heart, 0.042))
    pores = []
    for i in range(130):  # Evenly spread pores on the nucleus.
        w = 1 - 2 * (i + 0.5) / 130
        turn, ring = i * 2.399963, math.sqrt(1 - w * w)
        pores.append(
            shift(
                (0.0421 * ring * math.cos(turn), 0.0421 * ring * math.sin(turn), 0.0421 * w), heart
            )
        )
    parts.append(_balls("ribosome", 0.0014, pores))
    placed = 0
    while placed < 34:
        p = _inside(rng, 0, 0.082, 0)
        if math.dist(shift(p), heart) < 0.058:
            continue
        way = [rng.gauss(0, 1) for _ in range(3)]
        half = rng.uniform(0.006, 0.011) / math.hypot(*way)
        ends = [shift([a + s * half * b for a, b in zip(p, way, strict=True)]) for s in (-1, 1)]
        parts.append(_rod("mito", ends, 0.0042))
        parts += [_ball("mito", end, 0.0042) for end in ends]
        placed += 1
    loose = {"ribosome": [], "protein": []}
    for i in range(1100):
        p = shift(_inside(rng, 0, 0.09, 0))
        if math.dist(p, heart) > 0.045:
            loose["ribosome" if i % 2 else "protein"].append(p)
    parts += [_balls(mat, 0.0013, points) for mat, points in loose.items()]

    if true > 0.02:  # Large enough to show at its real size beside the cell.
        parts.append(_ball(look, (0.075 + true, 0, 0.017 + true), true))
        if coated:
            parts.append(_ball("clear", (0.075 + true, 0, 0.017 + true), true * 1.06))
        return _photo(parts, scale=9), 1.0
    swarm = []
    while len(swarm) < 90:
        way = [rng.gauss(0, 1) for _ in range(3)]
        far = (radius + size * rng.uniform(1.0, 26)) / math.hypot(*way)
        p = shift([w * far for w in way])
        if p[2] > 0.02:
            swarm.append(p)
    parts.append(_balls(look, size, swarm))
    near = (0.125, -0.055, 0.052)  # One particle, magnified.
    parts.append(
        _rod("steel", [(near[0], near[1], 0.016), (near[0], near[1], near[2] - 0.022)], 0.0016)
    )
    if look in ("oxygen", "gold", "ceramic") and radius_m <= 1.2e-8:
        kind = {"oxygen": "magnetite", "gold": "gold"}.get(look, "ceramic")
        parts += _particle(kind, radius_m, 0.024, near)
    else:
        parts.append(_ball(look, near, 0.024))
    if coated:
        parts.append(_ball("clear", near, 0.029))
    return _photo(parts, scale=9), size / true
