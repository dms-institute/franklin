"""Drawing recipes that let Studio photograph catalogue parts.

The engineering solids of a part are envelopes: a screw is two cylinders. A recipe
describes how the same part really looks, from the part's own published dimensions,
with threads, sockets, balls, windings and chamfers. `static/studio/photo-parts.js`
turns the steps into shapes.

A recipe is a picture only. Mass, clearance, collision and export never read it. Detail
that the catalogue does not publish (chip layouts, chamfers, tooth forms) is
illustrative, and `ILLUSTRATIVE` says so to anyone who asks.

Lengths in a recipe are millimetres in the part's own frame.
"""

# Tables of shapes read better on long lines, and l is a length.
# ruff: noqa: E501, E741
from __future__ import annotations

import hashlib
import itertools
import json
import math
import random
from collections.abc import Callable
from typing import Any

from .catalogue import CONTROLLER_BOARDS, LINEAR_GUIDES, NEMA_FRAMES, TSLOT_PROFILES, CatalogPart

ILLUSTRATIVE = (
    "Photo view: overall sizes come from the part. Fine detail that the catalogue does "
    "not publish, such as chip layouts, chamfers and tooth forms, is illustrative."
)

TAU = 2 * math.pi
#: Builders that carry a geometry of their own. Their mesh is the truth.
OWN_SHAPE = {"part_design", "custom_part", "imported"}
#: The only catalogue parts whose own solids include cuts.
CUT_IN_CATALOGUE = {"multirotor_frame", "cycloidal_reducer"}
#: ISO 261 coarse pitch by diameter in millimetres.
PITCH = {2: .4, 2.5: .45, 3: .5, 4: .7, 5: .8, 6: 1, 8: 1.25, 10: 1.5, 12: 1.75, 14: 2, 16: 2, 20: 2.5, 24: 3}

# name: (color, metal, roughness, finish). Finishes are those of Franklin Light.
STUFF: dict[str, tuple[str, float, float, int]] = {
    "steel": ("#C1C2C3", 1, .3, 0), "bright": ("#D2D3D4", 1, .14, 0), "chrome": ("#DCDDDF", 1, .12, 0),
    "black": ("#4A4B4E", 1, .34, 0), "stainless": ("#CAC9C6", 1, .24, 0), "ground": ("#C8C9CA", 1, .24, 6),
    "alu": ("#CBCCCE", 1, .32, 12), "blackalu": ("#17181A", 0, .4, 12), "cast": ("#A3A5A7", 1, .5, 12),
    "zinc": ("#C9CBCD", 1, .34, 0), "brass": ("#C8AC70", 1, .26, 0), "copper": ("#CC7F50", 1, .28, 0),
    "gold": ("#DBB96E", 1, .22, 0), "iron": ("#6E7378", 1, .45, 6), "sheet": ("#CCCDCE", 1, .36, 6),
    "rubber": ("#1D1F21", 0, .72, 14), "plastic": ("#24272A", 0, .5, 14), "white": ("#E9E9E4", 0, .42, 14),
    "nylon": ("#E4E0D2", 0, .45, 14), "blue": ("#2C5C9A", 0, .42, 14), "orange": ("#CE6528", 0, .46, 14),
    "chip": ("#1A1B1D", 0, .44, 14), "pcb": ("#0F4A2A", 0, .34, 15), "bluepcb": ("#12305E", 0, .34, 15),
    "carbon": ("#23262A", 0, .26, 13), "wood": ("#C09A6B", 0, .5, 7), "print": ("#A28C74", 0, .5, 16),
    "darkprint": ("#6B5949", 0, .5, 16), "wrap": ("#31475E", 0, .3, 0), "film": ("#2A2D31", 0, .28, 0),
    "red": ("#B3272A", 0, .42, 0), "wireblack": ("#1C1D1F", 0, .44, 0), "yellow": ("#D8B52A", 0, .42, 0),
    "glass": ("#0C1016", 0, .12, 0), "magnet": ("#A9ADB3", 1, .2, 0), "label": ("#DADBD6", 0, .5, 0),
    "blackpcb": ("#15181C", 0, .36, 15), "pcbrun": ("#1B6B40", 0, .3, 0), "bluepcbrun": ("#1F4C8C", 0, .3, 0), "blackpcbrun": ("#2A3038", 0, .3, 0),
    "silk": ("#E8E8E3", 0, .55, 0), "print1": ("#A9ABAC", 0, .5, 0), "etch": ("#4C4F53", 0, .6, 0), "shade": ("#5E6165", 1, .5, 0), "mould": ("#A88A1E", 0, .5, 0),
    "tin": ("#D0D1D0", 1, .28, 0), "sleeve": ("#1A1C20", 0, .34, 0), "terminal": ("#23538F", 0, .44, 14), "ferrite": ("#2C2D2F", 0, .62, 14),
    "resistor": ("#17181A", 0, .3, 0), "ceramic": ("#8C6F52", 0, .45, 0), "light": ("#DDE6E0", 0, .25, 0), "tantalum": ("#B9772A", 0, .45, 0),
    "window": ("#0B0C10", 0, .05, 0), "lens": ("#10131F", 0, .03, 0),
}

Move = list[float]


def at(x: float = 0, y: float = 0, z: float = 0, along: str = "z", turn: float = 0) -> Move:
    """Three rows of four. The step's own z axis points `along`; `turn` spins it about z first."""
    c, s = math.cos(turn), math.sin(turn)
    spin = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    lay = {"z": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "x": [[0, 0, 1], [0, 1, 0], [-1, 0, 0]],
           "y": [[1, 0, 0], [0, 0, 1], [0, -1, 0]], "-z": [[1, 0, 0], [0, -1, 0], [0, 0, -1]]}[along]
    rows = [[sum(lay[i][k] * spin[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    return [v for row, p in zip(rows, (x, y, z), strict=True) for v in (*row, p)]


def onto(face: str, x: float = 0, y: float = 0, z: float = 0) -> Move:
    """A place on an upright face: across is x, up is y, and z looks out of the part."""
    rows = {"x": ((0, 0, 1), (1, 0, 0)), "-x": ((0, 0, -1), (-1, 0, 0)), "-y": ((1, 0, 0), (0, 0, -1)), "y": ((-1, 0, 0), (0, 0, 1))}[face]
    return [*rows[0], x, *rows[1], y, 0, 1, 0, z]


def moved(t: Move, x: float, y: float) -> Move:
    """The same place, shifted along its own x and y."""
    return [v if i % 4 < 3 else v + t[i - 3] * x + t[i - 2] * y for i, v in enumerate(t)]


def figure(value: float) -> str:
    """A number as a label prints it: three figures, no trailing zeros."""
    return f"{float(f'{value:.3g}'):.10g}"


def ring(count: int, radius: float, z: float = 0, start: float = 0) -> list[Move]:
    return [at(radius * math.cos(start + i / count * TAU), radius * math.sin(start + i / count * TAU), z,
               turn=start + i / count * TAU) for i in range(count)]


def circle(radius: float, x: float = 0, y: float = 0, sides: int = 48) -> list[list[float]]:
    return [[x + radius * math.cos(i / sides * TAU), y + radius * math.sin(i / sides * TAU)] for i in range(sides)]


def hexagon(across: float, x: float = 0, y: float = 0) -> list[list[float]]:
    reach = across / math.sqrt(3)
    return [[x + reach * math.cos((i + .5) / 6 * TAU), y + reach * math.sin((i + .5) / 6 * TAU)] for i in range(6)]


def rounded(w: float, h: float, r: float, x: float = 0, y: float = 0, steps: int = 6) -> list[list[float]]:
    """A rectangle with round corners, counterclockwise."""
    r = min(r, w / 2 * .999, h / 2 * .999)
    out = []
    for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for k in range(steps + 1):
            a = (i + k / steps) * math.pi / 2
            out.append([x + sx * (w / 2 - r) + r * math.cos(a), y + sy * (h / 2 - r) + r * math.sin(a)])
    return out


class Recipe:
    """Collects steps. Every method takes the material first and `t`, the places to repeat the step, last."""

    def __init__(self, part: CatalogPart) -> None:
        self.part = part
        self.steps: list[dict[str, Any]] = []
        self.stuff: list[dict[str, Any]] = []
        self._known: dict[tuple, int] = {}

    def mm(self, key: str, default: float | None = None) -> float:
        value = self.part.parameters.get(key, None if default is None else default / 1000)
        if not isinstance(value, (int, float)):
            raise KeyError(key)
        return float(value) * 1000

    def solid(self, index: int) -> tuple[list[float], list[float]]:
        """Size and place of one envelope solid. Round ones give radius, inner radius, height."""
        s = self.part.solids[index]
        size = s.size_m or [s.radius_m or 0, s.inner_radius_m or 0, s.height_m or 0]
        return [v * 1000 for v in size], [v * 1000 for v in s.transform.position_m]

    def mat(self, name: str | tuple[str, float, float, int]) -> int:
        look = STUFF[name] if isinstance(name, str) else name
        if look not in self._known:
            self._known[look] = len(self.stuff)
            self.stuff.append({"color": look[0], "metal": look[1], "rough": look[2], "kind": look[3]})
        return self._known[look]

    def add(self, step: str, mat: Any, t: list[Move] | Move | None = None, **values: Any) -> None:
        if t is not None:
            values["t"] = [t] if t and isinstance(t[0], (int, float)) else t
        self.steps.append({"o": step, "m": self.mat(mat), **values})

    def lathe(self, mat: Any, profile: list, t: Any = None, soft: bool = False) -> None:
        self.add("turn" if soft else "lathe", mat, t, p=[list(p) for p in profile])

    def rod(self, mat: Any, r: float, z0: float, z1: float, k: float | None = None, t: Any = None) -> None:
        k = min(r * .12, (z1 - z0) * .2, .6) if k is None else k
        self.lathe(mat, [(0, z0), (r - k, z0), (r, z0 + k), (r, z1 - k), (r - k, z1), (0, z1)], t)

    def tube(self, mat: Any, r: float, inner: float, z0: float, z1: float, k: float | None = None, t: Any = None) -> None:
        if inner <= 0:
            return self.rod(mat, r, z0, z1, k, t)
        k = min((r - inner) * .16, (z1 - z0) * .1, .6) if k is None else k
        self.lathe(mat, [(inner + k, z0), (r - k, z0), (r, z0 + k), (r, z1 - k), (r - k, z1), (inner + k, z1), (inner, z1 - k), (inner, z0 + k)], t)

    def box(self, mat: Any, size: Any, c: Any = (0, 0, 0), k: float | None = None, t: Any = None) -> None:
        half = [v / 2 for v in size]
        self.add("box", mat, t, c=list(c), h=half, k=min(min(half) * .14, .6) if k is None else k)

    def prism(self, mat: Any, outline: list, z0: float, z1: float, holes: list | None = None, k: float | None = None,
              n: int = 1, t: Any = None, low: float | None = None) -> None:
        """An outline pushed from z0 to z1. `k` cuts its edges; `low` does so for the edge at z0 alone."""
        self.add("prism", mat, t, p=outline, z=[z0, z1], holes=[list(h) for h in holes or []], n=n,
                 k=min((z1 - z0) * .1, .35) if k is None else k, **({} if low is None else {"low": low}))

    def ball(self, mat: Any, c: Any, r: Any, t: Any = None) -> None:
        self.add("ball", mat, t, c=list(c), r=r)

    def wire(self, mat: Any, path: list, r: float, loop: bool = False, t: Any = None) -> None:
        self.add("wire", mat, t, p=[list(p) for p in path], r=r, loop=int(loop))

    # ---- things that many parts share ----
    def thread(self, mat: Any, d: float, z0: float, z1: float, pitch: float | None = None, t: Any = None) -> None:
        """An outside thread with a chamfered, closed end at z0."""
        r, pitch = d / 2, pitch or coarse(d)
        low, lead = r - .6 * pitch, min(.7 * pitch, (z1 - z0) / 3)
        self.lathe(mat, [(0, z0), (low, z0), (r, z0 + lead), (low, z0 + lead + .01), (0, z0 + lead + .01)], t)
        self.add("thread", mat, t, f=[[0, low], [.15, low], [.52, r], [.63, r]], pitch=pitch, z=[z0 + lead, z1])

    def socket(self, mat: Any, r: float, across: float, z0: float, z1: float) -> None:
        """A round plug with a hexagon socket cut into it."""
        self.prism(mat, circle(r), z0, z1, [hexagon(across)], k=0)

    def balls(self, r: float, radius: float, z: float = 0, count: int | None = None) -> None:
        count = count or max(5, int(TAU * radius / (2.35 * r)))
        self.ball("chrome", (0, 0, 0), r, ring(count, radius, z))

    def text(self, mat: Any, words: str, h: float, t: Any, wide: float = 0, **round_: float) -> None:
        """Printed or etched words, centred, `h` high and never longer than `wide`."""
        if words.strip():
            self.add("text", mat, t, s=words, h=h, wide=wide, **round_)

    def ink(self, mat: Any, lines: list, w: float, t: Any = None, **round_: float) -> None:
        """Flat lines on a face: printed marks and copper runs."""
        self.add("ink", mat, t, l=[[list(p) for p in line] for line in lines], w=w, **round_)

    def chip(self, size: Any, c: Any, legs: int = 0, word: str = "", around: bool = False) -> None:
        """A chip with its legs on two sides, or all `around`; `word` says what it does."""
        (w, d, h), (x, y, z) = size, c
        self.box("chip", size, c, k=min(size) * .06)
        spots: list[Move] = []
        for i in range(legs):
            u = (i + .5) / legs - .5
            spots += [at(x + w * u * .94, y + s * d / 2, z - h / 2, turn=0 if s > 0 else math.pi) for s in (-1, 1)]
            if around:
                spots += [at(x + s * w / 2, y + d * u * .94, z - h / 2, turn=-s * math.pi / 2) for s in (-1, 1)]
        if spots:
            wide, reach = w / legs * .42, min(.9, w * .12)
            self.box("tin", (wide, reach * .5, .12), (0, reach * .2, h * .42), .02, spots)
            self.box("tin", (wide, .12, h * .42), (0, reach * .45, h * .22), .02, spots)
            self.box("tin", (wide, reach * .55, .12), (0, reach * .72, .02), .02, spots)
        if word:
            self.text("print1", word, min(d * .24, w * .2), at(x, y + d * .06, z + h / 2 + .02))
            self.lathe("shade", [(0, 0), (min(w, d) * .05, 0), (0, .02)], at(x - w * .38, y - d * .38, z + h / 2 + .01))

    def screws(self, d: float, places: list[tuple[float, float]], z: float, mat: str = "black") -> None:
        """Socket head screws standing on a face at height z."""
        r, spots = d * .85, [at(x, y, z) for x, y in places]
        self.lathe(mat, [(0, 0), (r, 0), (r, d * .9), (r * .9, d), (d * .5, d), (d * .5, d * .45), (0, d * .45)], spots)

    def leads(self, mats: list[str], r: float, start: tuple[float, float, float], step: float, length: float, sign: int) -> None:
        for i, mat in enumerate(mats):
            y = start[1] + (i - (len(mats) - 1) / 2) * step
            self.wire(mat, [(start[0] + sign * length * u, y, start[2] - r * 2.2 * math.sin(u * math.pi) * .6) for u in (k / 8 for k in range(9))], r)

    def done(self) -> dict[str, Any]:
        return {"m": self.stuff, "s": self.steps}


def coarse(d: float) -> float:
    return PITCH.get(round(d, 1)) or PITCH[min(PITCH, key=lambda known: abs(known - d))]


RECIPES: dict[str, Callable[[Recipe], None]] = {}


def draws(*builders: str) -> Callable:
    def keep(function: Callable[[Recipe], None]) -> Callable[[Recipe], None]:
        RECIPES.update(dict.fromkeys(builders, function))
        return function
    return keep


# ------------------------------------------------------------------ fasteners
def shank(r: Recipe, d: float, length: float, mat: str) -> None:
    threaded = min(length, 2 * d + 12) if length > 2 * d + 14 else length
    r.thread(mat, d, -length, -length + threaded - coarse(d) * .3)
    r.rod(mat, d / 2 * (1 if threaded < length else .84), -length + threaded - coarse(d) * .3, .01, 0)


@draws("socket_head_screw")
def _(r: Recipe) -> None:
    d, hd, hh, af = r.mm("shank"), r.mm("head_d"), r.mm("head_h"), r.mm("socket")
    R, n, deep, mid = hd / 2, 44, hh * .5, af * .64
    knurl = [[(R - x) * math.cos(a * TAU / n), (R - x) * math.sin(a * TAU / n)] for a, x in ((0, 0), (.3, 0), (.5, hd * .014), (.8, hd * .014))]
    r.lathe("black", [(0, 0), (R - .06 * hd, 0), (R, .06 * hd), (R, hh * .16), (0, hh * .16)])
    r.prism("black", knurl, hh * .16, hh * .86, [[0, 0, mid]], 0, n)
    r.lathe("black", [(mid, hh * .86), (R, hh * .86), (R, hh * .92), (R - .07 * hd, hh), (mid, hh)])
    r.socket("black", mid, af, hh - deep, hh)
    r.rod("black", mid, 0, hh - deep, 0)
    shank(r, d, r.mm("length_m"), "black")


@draws("button_head_screw")
def _(r: Recipe) -> None:
    d, R, hh, af = r.mm("shank"), r.mm("head_d") / 2, r.mm("head_h"), r.mm("socket")
    mid = af * .6
    dome = [(mid + (R - mid) * math.sin(a), hh * (.16 + .84 * math.cos(a))) for a in (k / 10 * math.pi / 2 for k in range(11))]
    r.lathe("black", [(mid, 0), (R * .97, 0), *reversed(dome)], soft=True)
    r.socket("black", mid, af, hh * .4, hh)
    r.rod("black", mid, 0, hh * .4, 0)
    shank(r, d, r.mm("length_m"), "black")


@draws("countersunk_screw")
def _(r: Recipe) -> None:
    d, R, hh, af = r.mm("shank"), r.mm("head_d") / 2, r.mm("head_h"), r.mm("socket")
    mid, deep = af * .6, hh * .6
    r.lathe("black", [(0, 0), (d / 2, 0), (R, hh * .93), (R, hh), (mid, hh), (mid, hh - deep), (0, hh - deep)])
    r.socket("black", mid, af, hh - deep, hh)
    shank(r, d, r.mm("length_m"), "black")


@draws("set_screw")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    af = r.solid(1)[0][0] * 1.0
    low = R - .6 * coarse(2 * R)
    af = min(af, low * 1.45)
    r.lathe("black", [(0, -h / 2 + R * .3), (R * .4, -h / 2), (low, -h / 2), (R, -h / 2 + .5), (low, -h / 2 + .6), (0, -h / 2 + .6)])
    r.add("thread", "black", f=[[0, low], [.15, low], [.52, R], [.63, R]], pitch=coarse(2 * R), z=[-h / 2 + .5, h / 2 - .3])
    r.socket("black", low, af, 0, h / 2)
    r.rod("black", low, -h / 2 + .5, 0, 0)


def nut(r: Recipe, mat: str, af: float, d: float, z0: float, z1: float, top: int = 1) -> None:
    bore = d / 2
    r.add("hex", mat, at(turn=math.pi / 6), af=af, z=[z0, z1], r=bore * 1.03, top=top, low=1)
    r.add("thread", mat, f=[[0, bore * 1.02], [.15, bore * 1.02], [.52, bore * .86], [.63, bore * .86]], pitch=coarse(d), z=[z0 + .25, z1 - .25], inside=1)


@draws("hex_nut")
def _(r: Recipe) -> None:
    h = r.mm("height") / 2
    nut(r, "zinc", r.mm("across_flats"), 2 * r.solid(1)[0][0], -h, h)


@draws("nyloc_nut")
def _(r: Recipe) -> None:
    (_r, _i, h), (_x, _y, z) = r.solid(0)
    top, af, bore = r.mm("height_m") / 2, r.mm("across_flats"), r.solid(2)[0][0]
    nut(r, "zinc", af, 2 * bore, z - h / 2, z + h / 2, 0)
    r.lathe("zinc", [(af * .4, z + h / 2 - .1), (af * .47, z + h / 2 - .1), (af * .46, top - .5), (af * .43, top), (af * .39, top), (af * .4, top - .3)], soft=True)
    r.tube("blue", af * .4, bore * .93, z + h / 2 - .1, top - .25)


@draws("washer")
def _(r: Recipe) -> None:
    (R, i, h), _p = r.solid(0)
    r.tube("stainless", R, i, -h / 2, h / 2, h * .12)


@draws("threaded_rod")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    r.thread("stainless", 2 * R, -h / 2, h / 2 - .1)
    r.rod("stainless", R - .6 * coarse(2 * R), h / 2 - .5, h / 2, .1)


@draws("dowel_pin")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    r.rod("bright", R, -h / 2, h / 2, R * .22)


@draws("heat_set_insert")
def _(r: Recipe) -> None:
    (R, i, h), _p = r.solid(0)
    n = max(18, int(R * 14))
    teeth = [[x * math.cos(a * TAU / n), x * math.sin(a * TAU / n)] for a, x in ((0, R), (.5, R * .93))]
    for z0, z1 in ((-h * .32, -h * .04), (h * .12, h * .46)):
        r.prism("brass", teeth, z0, z1, [[0, 0, i]], h * .03, n)
    r.lathe("brass", [(i, -h / 2), (R * .84, -h / 2), (R * .86, h * .5), (i, h * .5)])


@draws("hex_standoff")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    bore = r.solid(1)[0][0]
    r.add("hex", "brass", af=R * math.sqrt(3), z=[-h / 2, h / 2], r=bore, top=1, low=1)
    r.add("thread", "brass", f=[[0, bore], [.15, bore], [.52, bore * .84], [.63, bore * .84]], pitch=coarse(2 * bore), z=[-h / 2 + .3, h / 2 - .3], inside=1)


@draws("tee_nut")
def _(r: Recipe) -> None:
    (w, l, t), _p = r.solid(0)
    (nw, _nl, nt), (_x, _y, nz) = r.solid(1)
    bore = min(float(str(r.part.parameters.get("size", "M5")).lstrip("M")) / 2, nw * .4)
    top = nz + nt / 2
    r.prism("zinc", rounded(w, l, .4), -t / 2, t / 2, [[0, 0, bore]], .5)
    r.prism("zinc", rounded(nw, l, .3), t / 2, top, [[0, 0, bore]], .2)
    r.add("thread", "zinc", f=[[0, bore], [.15, bore], [.52, bore * .85], [.63, bore * .85]], pitch=coarse(2 * bore), z=[-t / 2 + .3, top - .2], inside=1)


@draws("shaft_collar")
def _(r: Recipe) -> None:
    (R, i, h), _p = r.solid(0)
    gap = max(.6, R * .1)
    a, b = math.asin(gap / 2 / R), math.asin(min(.9, gap / 2 / i))
    outer = [[R * math.cos(a + k / 60 * (TAU - 2 * a)), R * math.sin(a + k / 60 * (TAU - 2 * a))] for k in range(61)]
    inner = [[i * math.cos(b + k / 40 * (TAU - 2 * b)), i * math.sin(b + k / 40 * (TAU - 2 * b))] for k in range(41)]
    r.prism("black", outer + inner[::-1], -h / 2, h / 2)
    # The two clamping ears, and the screw that pulls them together.
    (long, wide, tall), (x, _y, _z) = r.solid(1)
    m, near, far = (R + i) / 2, x - long / 2, x + long / 2
    a, b = math.asin(gap / 2 / m), math.acos(max(-1, min(1, near / m)))
    ear = [[far, gap / 2], [far, wide / 2], [near, wide / 2]] + [[m * math.cos(b + k / 16 * (a - b)), m * math.sin(b + k / 16 * (a - b))] for k in range(17)]
    r.prism("black", ear, -tall / 2, tall / 2, k=.25)
    r.prism("black", [[p, -q] for p, q in reversed(ear)], -tall / 2, tall / 2, k=.25)
    d = tall * .42
    r.lathe("steel", [(0, 0), (d * .8, 0), (d * .8, d), (d * .45, d), (d * .45, d * .4), (0, d * .4)], at((R + far) / 2, wide / 2 - d * .6, 0, "y"))


# ------------------------------------------------------------------ bearings
def races(r: Recipe, bore: float, outer: float, w: float, mat: str = "bright") -> tuple[float, float, float]:
    """Inner and outer ring with ground grooves. Gives ball radius, ball circle and half width."""
    mid, size, h = (bore + outer) / 2, (outer - bore) * .3, w / 2
    size = min(size, w * .42)
    lip = size * .56
    arc = [math.radians(a) for a in range(-52, 53, 13)]
    r.lathe(mat, [(outer - .4, -h), (outer, -h + .4), (outer, h - .4), (outer - .4, h), (mid + lip, h), *[(mid + size * math.cos(a) * 1.02, size * math.sin(a) * 1.02) for a in reversed(arc)], (mid + lip, -h)])
    r.lathe(mat, [(bore + .4, -h), (mid - lip, -h), *[(mid - size * math.cos(a) * 1.02, size * math.sin(a) * 1.02) for a in arc], (mid - lip, h), (bore + .4, h), (bore, h - .4), (bore, -h + .4)])
    return size, mid, h


def stamp(r: Recipe, name: str, radius: float, z: float, high: float) -> None:
    """The designation etched round the face of a ring."""
    for turn in (0, math.pi):
        r.text("etch", name, high, at(0, 0, z + .04, turn=turn + .5), wide=radius * 1.3, ring=radius)


def sizes(r: Recipe) -> tuple[float, float, float]:
    return r.mm("bore") / 2, r.mm("outer") / 2, r.mm("width")


@draws("ball_bearing")
def _(r: Recipe) -> None:
    bore, outer, w = sizes(r)
    size, mid, h = races(r, bore, outer, w)
    name = str(r.part.parameters.get("designation", "")).upper()
    stamp(r, name, (outer + mid + size * .6) / 2, h, (outer - mid - size * .6) * .5)
    if "RS" in name or "ZZ" in name:
        mat, lip = ("rubber", .56) if "RS" in name else ("sheet", .5)
        for s in (-1, 1):
            face = s * (h - .25)
            r.lathe(mat, [(mid - size * lip - .05, face), (mid - size * .3, face), (mid - size * .2, face - s * .15), (mid + size * .25, face - s * .15), (mid + size * .35, face), (mid + size * lip + .05, face), (mid + size * lip + .05, face - s * .5), (mid - size * lip - .05, face - s * .5)])
    else:
        r.balls(size, mid)
        r.tube("brass", mid + size * .3, mid - size * .3, -size * .4, size * .4)


@draws("angular_contact_bearing")
def _(r: Recipe) -> None:
    bore, outer, w = sizes(r)
    size, mid, _h = races(r, bore, outer, w)
    stamp(r, str(r.part.parameters.get("designation", "")), (outer + mid + size * .6) / 2, _h, (outer - mid - size * .6) * .5)
    r.balls(size, mid)
    r.tube("nylon", mid + size * .35, mid - size * .25, -size * .75, size * .75)


@draws("thrust_bearing")
def _(r: Recipe) -> None:
    bore, outer, w = sizes(r)
    mid, h, size = (bore + outer) / 2, w / 2, min(w * .27, (outer - bore) * .32)
    for s in (-1, 1):
        r.lathe("bright", [(bore, s * h), (outer - .3, s * h), (outer, s * (h - .3)), (outer, s * size * .72), (mid + size * .7, s * size * .72), (mid, s * size), (mid - size * .7, s * size * .72), (bore, s * size * .72)])
    r.balls(size, mid)
    r.tube("brass", outer - .8, bore + .8, -size * .28, size * .28)


def rollers(r: Recipe, radius: float, mid: float, half: float, tilt: float = 0) -> None:
    count = max(8, int(TAU * mid / (radius * 2.4)))
    c, s, spots = math.cos(tilt), math.sin(tilt), []
    for i in range(count):
        a = i / count * TAU
        u, v = math.cos(a), math.sin(a)
        spots.append([u * c, -v, u * s, mid * u, v * c, u, v * s, mid * v, -s, 0, c, 0])
    r.rod("chrome", radius, -half, half, radius * .15, spots)


@draws("needle_roller_bearing")
def _(r: Recipe) -> None:
    bore, outer, w = sizes(r)
    h, wall = w / 2, (outer - bore) * .28
    r.lathe("bright", [(outer - wall, -h + wall), (bore + .15, -h + wall), (bore + .15, -h), (outer - .3, -h), (outer, -h + .3), (outer, h - .3), (outer - .3, h), (bore + .15, h), (bore + .15, h - wall), (outer - wall, h - wall)])
    pin = (outer - wall - bore) / 2
    rollers(r, pin * .96, bore + pin, h - wall * 1.6)


@draws("tapered_roller_bearing")
def _(r: Recipe) -> None:
    bore, outer, w = sizes(r)
    h, wide = w / 2, outer - bore
    r.lathe("bright", [(outer - wide * .13, -h * .7), (outer - .4, -h * .7), (outer, -h * .6), (outer, h - .4), (outer - .4, h), (outer - wide * .3, h)])
    r.lathe("bright", [(bore, -h), (bore + wide * .42, -h), (bore + wide * .42, -h * .78), (bore + wide * .33, -h * .72), (bore + wide * .17, h * .7), (bore + wide * .2, h * .8), (bore, h * .8)])
    size, mid = wide * .165, bore + wide * .47
    rollers(r, size, mid, h * .66, -.2)
    r.lathe("sheet", [(mid + size * .9, -h * .82), (mid + size * 1.02, -h * .74), (mid + size * .2, h * .84), (mid, h * .84)])


@draws("crossed_roller_bearing")
def _(r: Recipe) -> None:
    bore, outer, w = sizes(r)
    h, mid = w / 2, (bore + outer) / 2
    size = min(w * .3, (outer - bore) * .24)
    r.lathe("bright", [(mid + .25, -h), (outer - .4, -h), (outer, -h + .4), (outer, h - .4), (outer - .4, h), (mid + .25, h), (mid + .25, size), (mid + size, 0), (mid + .25, -size)])
    r.lathe("bright", [(bore + .4, -h), (mid - .25, -h), (mid - .25, -size), (mid - size, 0), (mid - .25, size), (mid - .25, h), (bore + .4, h), (bore, h - .4), (bore, -h + .4)])
    rollers(r, size * .68, mid, size * .6, math.pi / 4)
    r.rod("steel", w * .12, h - .15, h + .02, .03, ring(8, (outer + mid) / 2 + .6))


@draws("plain_bushing")
def _(r: Recipe) -> None:
    (R, i, h), _p = r.solid(0)
    r.tube("brass", R, i, -h / 2, h / 2)


@draws("linear_bushing")
def _(r: Recipe) -> None:
    bore, outer, h = r.mm("bore") / 2, r.mm("outer") / 2, r.mm("length") / 2
    wall, g = (outer - bore) * .3, h * .72
    r.lathe("bright", [(outer - wall, -h), (outer - .3, -h), (outer, -h + .3), (outer, -g - .5), (outer - .35, -g - .5), (outer - .35, -g + .5), (outer, -g + .5), (outer, g - .5), (outer - .35, g - .5), (outer - .35, g + .5), (outer, g + .5), (outer, h - .3), (outer - .3, h), (outer - wall, h)])
    for s in (-1, 1):
        r.tube("rubber", outer - wall, bore + .1, s * h - (.9 if s > 0 else 0) - .15 * s, s * h + (0 if s > 0 else .9) - .15 * s)
    r.tube("white", outer - wall, bore + .5, -h + 1, h - 1)
    r.text("etch", str(r.part.parameters.get("series", "")), h * .2, beside_shaft(-.8, 0, level=True), wide=outer * 1.2, roll=outer + .02)
    ball = min(.8, bore * .16)
    r.ball("chrome", (0, 0, 0), ball, [m for k in range(int((h - 2) / ball / 1.1)) for m in ring(5, bore + ball * .95, -h + 2 + k * ball * 2.2)])


# ------------------------------------------------------------------ housings
def insert(r: Recipe, bore: float, outer: float, half: float, t: Move) -> None:
    """The ball bearing insert of a housed unit, with its set screws."""
    r.tube("bright", bore + (outer - bore) * .38, bore, -half, half, .4, t)
    r.tube("rubber", outer * .97, bore + (outer - bore) * .38, -half * .5, half * .5, .3, t)
    r.tube("bright", outer, outer * .9, -half * .62, half * .62, .4, t)


@draws("pillow_block")
def _(r: Recipe) -> None:
    (l, w, foot), _p = r.solid(0)
    (R, bore, _h), (_x, _y, z) = r.solid(1)
    bolt, span = r.mm("bolt_d") / 2, r.mm("bolt_span") / 2
    slot = rounded(bolt * 3.1, bolt * 2.1, bolt * 1.04)
    r.prism("cast", rounded(l, w, w * .32), 0, foot, [[[x + s * span, y] for x, y in slot] for s in (-1, 1)], foot * .12)
    # The body: a round head whose cheeks run down into the foot.
    a0 = -.35
    head = [[R * math.sin(a), z + R * math.cos(a)] for a in (math.pi / 2 - a0 - k / 40 * (math.pi - 2 * a0) for k in range(41))]
    head = [[R * 1.42, foot * .8], [R * 1.12, foot * 1.35], *head, [-R * 1.12, foot * 1.35], [-R * 1.42, foot * .8]]
    # Drawn in x and height, then pushed across y.
    stand = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0]
    race = r.solid(3)[0][0]
    r.prism("cast", head, -w * .34, w * .34, [[0, z, race * 1.06]], w * .05, t=stand)
    insert(r, bore, race * 1.06, r.solid(3)[0][2] / 2, at(0, 0, z, "y"))
    r.text("etch", str(r.part.parameters.get("designation", "")), foot * .3, onto("-y", 0, -w / 2 - .03, foot * .45), wide=l * .4)
    r.rod("brass", 2.2, 0, 5, .5, at(R * .5, 0, z + R * .8))


@draws("flange_bearing_unit")
def _(r: Recipe) -> None:
    (w, _w, t), _p = r.solid(0)
    (R, bore, h), (_x, _y, z) = r.solid(1)
    pitch, bolt = r.mm("bolt_pitch") / 2, r.mm("bolt_d") / 2
    race = r.solid(2)[0][0]
    r.prism("cast", rounded(w, w, w * .16), 0, t, [[0, 0, race]] + [[x * pitch, y * pitch, bolt] for x in (-1, 1) for y in (-1, 1)], t * .12)
    r.lathe("cast", [(race, t * .5), (R * 1.25, t * .8), (R * 1.14, t * 1.3), (R, z + h * .3), (R * .95, z + h * .36), (race, z + h * .36)], soft=True)
    insert(r, bore, race, h * .5, at(0, 0, z))


@draws("shaft_support")
def _(r: Recipe) -> None:
    (l, w, foot), _p = r.solid(0)
    (b, _w, top), _q = r.solid(1)
    bore, z = r.mm("bore_m") / 2, r.mm("centre_height_m")
    screw = max(1.6, w * .17)
    side = (l + b) / 4
    outline = [[-l / 2, 0], [l / 2, 0], [l / 2, foot], [b / 2, foot], [b / 2, top - 1.5], [b / 2 - 1.5, top], [.6, top], [.6, z], [-.6, z], [-.6, top], [-b / 2 + 1.5, top], [-b / 2, top - 1.5], [-b / 2, foot], [-l / 2, foot]]
    ear = [k / 24 * TAU for k in range(25)]
    slit = math.asin(.6 / bore)
    hole = [[bore * math.sin(slit + a / TAU * (TAU - 2 * slit)), z + bore * math.cos(slit + a / TAU * (TAU - 2 * slit))] for a in ear]
    outline[7:9] = hole
    r.prism("alu", outline, -w / 2, w / 2, k=.3, t=[1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0])
    r.screws(screw * 1.6, [(-side, 0), (side, 0)], foot)
    r.lathe("black", [(0, 0), (screw * 1.3, 0), (screw * 1.3, screw), (0, screw)], at(b / 2 - .4, 0, (z + bore + top) / 2, "x"))


# ------------------------------------------------------------------ gears, belts, chain
def involute(teeth: int, module: float, root: float | None = None) -> list[list[float]]:
    """One tooth, centred on the x axis, 20 degree pressure angle."""
    rp = module * teeth / 2
    tip, root, base = rp + module, root or rp - 1.25 * module, rp * math.cos(math.radians(20))

    def inv(a: float) -> float:
        return math.tan(a) - a

    def half(at_radius: float) -> float:
        a = math.acos(min(1, base / max(at_radius, base)))
        return math.pi / 2 / teeth + inv(math.radians(20)) - inv(a)

    radii = [max(root, base) + (tip - max(root, base)) * k / 6 for k in range(7)]
    flank = [(root, min(half(base) * 1.12, math.pi / teeth * .96)), *[(x, half(x)) for x in radii]]
    points = [(x, -a) for x, a in flank] + [(x, a) for x, a in reversed(flank)]
    return [[x * math.cos(a), x * math.sin(a)] for x, a in points]


@draws("spur_gear")
def _(r: Recipe) -> None:
    teeth, module, face = int(r.part.parameters["teeth"]), r.mm("module_m"), r.mm("face_width_m") / 2
    bore = r.mm("bore_m") / 2
    (hub, _i, h), _p = r.solid(len(r.part.solids) - 1)
    mat = "white" if "acetal" in r.part.material.lower() or "POM" in r.part.material else "steel"
    r.prism(mat, involute(teeth, module), -face, face, [[0, 0, bore]], min(.25, module * .15), teeth)
    if h / 2 > face:
        for s in (-1, 1):
            low, high = sorted((s * face * .98, s * h / 2))
            r.tube(mat, hub, bore, low, high)
        r.rod("black", min(1.6, (h / 2 - face) * .3), bore, hub + .05, .1, at(0, 0, (h / 2 + face) / 2, "x"))


@draws("bevel_gear")
def _(r: Recipe) -> None:
    teeth, module, bore = int(r.part.parameters["teeth"]), r.mm("module_m"), r.mm("bore_m") / 2
    s = r.part.solids[0]
    big, small, h, z = s.radius_m * 1000, s.top_radius_m * 1000, s.height_m * 1000, s.transform.position_m[2] * 1000 - s.height_m * 500
    tooth, rings = involute(teeth, module), []
    for k in range(5):
        u = k / 4
        scale = (big + (small - big) * u) / (module * teeth / 2 + module)
        rings.append([[x * scale, y * scale, z + h * u] for i in range(teeth) for x, y in ([p[0] * math.cos(i / teeth * TAU) - p[1] * math.sin(i / teeth * TAU), p[0] * math.sin(i / teeth * TAU) + p[1] * math.cos(i / teeth * TAU)] for p in tooth)])
    r.add("skin", "steel", g=rings)
    (hub, _i, hh), (_x, _y, hz) = r.solid(1)
    r.tube("steel", hub, bore, hz - hh / 2, hz + hh / 2)
    r.rod("glass", bore, z + h - .05, z + h + .02, 0)


@draws("gear_rack")
def _(r: Recipe) -> None:
    (l, w, _h), (_x, _y, z) = r.solid(0)
    module, teeth = r.mm("module_m"), int(r.part.parameters["teeth"])
    low = z - r.solid(0)[0][2] / 2
    top = r.solid(1)[1][2] + r.solid(1)[0][2] / 2
    step, tan, pitch = math.pi * module, math.tan(math.radians(20)), top - module
    line = []
    for i in range(teeth):
        x = (i - (teeth - 1) / 2) * step
        a, b = step / 4 + 1.25 * module * tan, step / 4 - module * tan
        line += [[x - a, pitch - 1.25 * module], [x - b, top], [x + b, top], [x + a, pitch - 1.25 * module]]
    line = [p for p in line if -l / 2 < p[0] < l / 2]
    outline = [[-l / 2, low], [l / 2, low], [l / 2, line[-1][1]], *reversed(line), [-l / 2, line[0][1]]]
    r.prism("ground", outline, -w / 2, w / 2, k=0, t=[1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0])


def gt2(teeth: int) -> list[list[float]]:
    """One GT2 groove and the land after it."""
    R, a = teeth * 2 / TAU - .254, TAU / teeth
    groove = [[R - .72 * math.sin(math.pi * k / 6), (-.6 + 1.2 * k / 6) / R] for k in range(7)]
    return [[x * math.cos(b), x * math.sin(b)] for x, b in [*groove, [R, a * .5]]]


@draws("gt2_pulley", "idler_pulley")
def _(r: Recipe) -> None:
    teeth, bore, idler = int(r.part.parameters["teeth"]), r.mm("bore_m") / 2, "toothed" in r.part.parameters
    flange, inside = r.solid(1)[0][0], (r.solid(0)[0][1] if idler else bore)
    zs = sorted((r.solid(1)[1][2], r.solid(2)[1][2]))
    t = r.solid(1)[0][2] / 2
    if idler and not r.part.parameters["toothed"]:
        r.tube("alu", teeth * 2 / TAU - .25, inside, zs[0], zs[1], 0)
    else:
        r.prism("alu", gt2(teeth), zs[0], zs[1], [[0, 0, inside]], 0, teeth)
    for z in zs:
        s = 1 if z > 0 else -1
        r.lathe("alu", [(inside, z - s * t), (flange - .9, z - s * t), (flange, z + s * t * .2), (flange, z + s * t), (inside, z + s * t)])
    if idler:
        size, mid, _h = races(r, bore, inside, (zs[1] - zs[0]) + 1.4)
        for s in (-1, 1):
            z = s * (zs[1] + .45)
            r.tube("sheet", mid + size * .6, mid - size * .6, z - .1, z + .1)
        return
    (hub, _i, h), (_x, _y, z) = r.solid(3)
    r.tube("alu", hub, bore, z - h / 2, zs[0])
    for turn in (0, math.pi / 2):
        spot = at(hub * .8 * math.cos(turn), hub * .8 * math.sin(turn), (z - h / 2 + zs[0]) / 2, "x")
        if turn:
            spot = at(0, hub * .8, (z - h / 2 + zs[0]) / 2, "y")
        r.lathe("black", [(0, 0), (1.5, 0), (1.5, hub * .2 + .05), (.8, hub * .2 + .05), (.8, hub * .1), (0, hub * .1)], spot)


@draws("chain_sprocket")
def _(r: Recipe) -> None:
    teeth, pitch, rp = int(r.part.parameters["teeth"]), r.mm("pitch_m"), r.mm("pitch_diameter_m") / 2
    bore, tip = r.mm("bore_m") / 2, r.solid(0)[0][0]
    w, (hub, _i, h) = r.solid(0)[0][2] / 2, r.solid(1)[0]
    seat, a = pitch * .335, math.pi / teeth
    arc = [(rp + seat * math.cos(math.pi - k), seat * math.sin(math.pi - k)) for k in (1.05 - i / 8 * 2.1 for i in range(9))]
    arc = [[x, y] for x, y in sorted(arc, key=lambda p: p[1])]
    outline = [*arc, [tip * math.cos(a * .86), tip * math.sin(a * .86)], [tip * math.cos(a * 1.14), tip * math.sin(a * 1.14)]]
    r.prism("steel", outline, -w, w, [[0, 0, bore]], min(.7, w * .2), teeth)
    r.tube("steel", hub, bore, -h / 2, h / 2, .5)


@draws("roller_chain")
def _(r: Recipe) -> None:
    pitch = r.mm("pitch_m")
    rollers_at = [s.transform.position_m[0] * 1000 for s in r.part.solids if s.shape == "cylinder"]
    step = rollers_at[1] - rollers_at[0] if len(rollers_at) > 1 else pitch
    boxes = [(s.size_m, s.transform.position_m) for s in r.part.solids if s.shape == "box"]
    high = boxes[0][0][2] * 500
    outer, inner, t = abs(boxes[0][1][1]) * 1000, abs(boxes[1][1][1]) * 1000, boxes[0][0][1] * 1000
    roll = next(s for s in r.part.solids if s.shape == "cylinder")
    R, half = roll.radius_m * 1000, roll.height_m * 500
    lobe = [k / 14 * math.pi - math.pi / 2 for k in range(15)]
    right = [[step / 2 + high * math.cos(a), high * math.sin(a)] for a in lobe]
    plate = [*right, [0, high * .72], *[[-x, -y] for x, y in right], [0, -high * .72]]
    place = lambda x, y: [1, 0, 0, x, 0, 0, -1, y, 0, 1, 0, 0]  # noqa: E731
    middles = [(a + step / 2) for a in rollers_at[:-1]]
    for odd, y in ((0, outer), (1, inner)):
        spots = [place(x, s * y) for x in middles[odd::2] for s in (-1, 1)]
        if spots:
            r.prism("iron", plate, -t / 2, t / 2, k=t * .12, t=spots)
    r.rod("bright", R, -half, half, .3, [at(x, 0, 0, "y") for x in rollers_at])
    r.rod("steel", R * .5, -outer - t * .9, outer + t * .9, .3, [at(x, 0, 0, "y") for x in rollers_at])


@draws("timing_belt")
def _(r: Recipe) -> None:
    l, w, pitch = r.mm("length_m"), r.mm("width_m"), r.mm("pitch_m")
    t = r.solid(0)[0][0]
    teeth, x0, back = int(l / pitch), -t / 2, t / 2
    base = back - t * .46
    line = [[base, -l / 2]]
    for i in range(teeth):
        z = -l / 2 + (i + .5) * pitch
        line += [[base, z - pitch * .28], [x0 + .1, z - pitch * .2], [x0, z], [x0 + .1, z + pitch * .2], [base, z + pitch * .28]]
    line += [[base, l / 2], [back, l / 2], [back, -l / 2]]
    r.prism("rubber", line, -w / 2, w / 2, k=0, t=[1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0])


@draws("timing_belt_loop")
def _(r: Recipe) -> None:
    w, t, pitch = r.mm("width_m"), r.part.solids[0].size_m[1] * 1000, r.mm("pitch_m")
    middle = []
    for s in r.part.solids:
        x, y = (v * 1000 for v in s.transform.position_m[:2])
        a, half = s.transform.rotation_euler_xyz_rad[2], s.size_m[0] * 460
        middle.append(((x, y), (math.cos(a) * half, math.sin(a) * half)))
    line = []
    for i, ((x, y), (dx, dy)) in enumerate(middle):
        nx, ny = middle[(i + 1) % len(middle)][0]
        if dx * (nx - x) + dy * (ny - y) < 0:
            dx, dy = -dx, -dy
        line += [(x - dx, y - dy), (x + dx, y + dy)]
    spans = [math.dist(a, line[(i + 1) % len(line)]) for i, a in enumerate(line)]
    total = sum(spans)
    turn = 1 if sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(line, line[1:] + line[:1], strict=True)) > 0 else -1

    def spot(d: float, off: float) -> list[float]:
        d %= total
        for i, span in enumerate(spans):
            if d <= span and span:
                a, b = line[i], line[(i + 1) % len(line)]
                ux, uy = (b[0] - a[0]) / span, (b[1] - a[1]) / span
                return [a[0] + ux * d + uy * turn * off, a[1] + uy * d - ux * turn * off]
            d -= span
        return list(line[0])

    teeth = max(3, round(total / pitch))
    step = total / teeth
    outer = [spot((i + .5 * k) * step, t / 2) for i in range(teeth) for k in (0, 1)]
    inner = [spot((i + u) * step, off * t) for i in range(teeth) for u, off in ((.2, .04), (.32, -.42), (.5, -.5), (.68, -.42), (.8, .04))]
    r.prism("rubber", outer, -w / 2, w / 2, [inner], 0)


@draws("belt_reduction")
def _(r: Recipe) -> None:
    places = []
    for s, key in zip(r.part.solids, ("driver_teeth", "driven_teeth"), strict=False):
        R, h, x = s.radius_m * 1000, s.height_m * 500, s.transform.position_m[0] * 1000
        n = int(r.part.parameters[key])
        a = TAU / n
        groove = [((R - .6) - 1.9 * math.sin(math.pi * k / 6), (-.3 + .6 * k / 6) * a) for k in range(7)]
        points = [[q * math.cos(b), q * math.sin(b)] for q, b in [*groove, (R - .6, .5 * a)]]
        bore = min(8, R * .3)
        r.prism("alu", points, -h, h, [[0, 0, bore]], 0, n, at(x))
        for side in (-1, 1):
            low, high = sorted((side * h, side * (h + 1.4)))
            r.tube("alu", R + 2, bore, low, high, t=at(x))
        places.append((x, R))
    (xa, ra), (xb, rb) = places
    lean = math.asin((rb - ra) / (xb - xa))
    a0 = math.pi / 2 + lean

    def around(off: float) -> list[list[float]]:
        big = [[xb + (rb + off) * math.cos(a), (rb + off) * math.sin(a)] for a in (-a0 + k / 48 * 2 * a0 for k in range(49))]
        small = [[xa + (ra + off) * math.cos(a), (ra + off) * math.sin(a)] for a in (a0 + k / 30 * (TAU - 2 * a0) for k in range(31))]
        return big + small

    w = r.mm("width_m") / 2 - .4
    r.prism("rubber", around(1.7), -w, w, [around(-.5)], 0)


@draws("cable_carrier")
def _(r: Recipe) -> None:
    (l, w, h), _p = r.solid(0)
    pitch = r.mm("pitch_m")
    count = max(2, round(l / pitch))
    step, wall = l / count, max(1.2, w * .1)
    lobe = [k / 10 * math.pi - math.pi / 2 for k in range(11)]
    side = [[step * .5 + h * .28 * math.cos(a), h / 2 * math.sin(a)] for a in lobe]
    plate = [*side, *[[-x * .92, -y] for x, y in side]]
    plate = [[max(-step * .62, min(step * .62, x)), y] for x, y in plate]
    lay = lambda x, y: [1, 0, 0, x, 0, 0, -1, y, 0, 1, 0, 0]  # noqa: E731
    xs = [-l / 2 + step * (i + .5) for i in range(count)]
    for odd in (0, 1):
        y = w / 2 - wall * (.35 + .5 * odd)
        r.prism("plastic", plate, -wall * .35, wall * .35, k=.15, t=[lay(max(-l / 2 + step * .62, min(l / 2 - step * .62, x)), s * y) for x in xs[odd::2] for s in (-1, 1)])
    for z in (-1, 1):
        r.box("plastic", (step * .42, w - wall * 2, wall), (0, 0, z * (h / 2 - wall / 2)), t=[at(x) for x in xs])


# ------------------------------------------------------------------ rails, shafts, stock
def standing(length: float) -> tuple[float, float]:
    return -length / 2, length / 2


def tslot(profile: str) -> tuple[list[list[float]], list[list[float]]]:
    """The section of a slotted extrusion, and its bores."""
    spec = TSLOT_PROFILES[profile]
    size, wide = spec["size"] * 1000, spec.get("width", spec["size"]) * 1000
    h, slot, lip, cells = size / 2, spec["slot"] * 500, spec["wall"] * 1000, max(1, round(wide / size))
    core, web = h * .4, h * .13
    c = min(slot + h * .27, h - lip - web - .2)
    groove = [(slot, 0), (slot, lip), (c, lip), (c, h - c - web), (core - web, h - core)]
    groove = [*[(-u, v) for u, v in groove], *[(u, v) for u, v in reversed(groove)]]
    corner = h * .1
    out: list[list[float]] = []
    # Each side runs counterclockwise: along (dx, dy), with inward (-dy, dx).
    for (dx, dy), half, off, count in (((0, 1), h, wide / 2, 1), ((-1, 0), wide / 2, h, cells), ((0, -1), h, wide / 2, 1), ((1, 0), wide / 2, h, cells)):
        place = lambda u, v, dx=dx, dy=dy, off=off: [dx * u + dy * (off - v), dy * u - dx * (off - v)]  # noqa: E731
        out.append(place(-half + corner, 0))
        for i in range(count):
            mid = (i - (count - 1) / 2) * size
            out += [place(mid + u, v) for u, v in groove]
        out += [place(half - corner, 0), place(half - corner * .3, corner * .3)]
    bores = [[(i - (cells - 1) / 2) * size, 0, spec["bore"] * 500] for i in range(cells)]
    return out, bores


@draws("tslot_extrusion")
def _(r: Recipe) -> None:
    outline, bores = tslot(str(r.part.parameters["profile"]))
    low, high = bounds(r.part)
    flat = high[0] - low[0] >= high[1] - low[1] - .1
    r.prism("alu", outline, low[2], high[2], bores, .12, t=at(turn=0 if flat else math.pi / 2))


@draws("angle_profile")
def _(r: Recipe) -> None:
    z0, z1 = standing(r.mm("length_m"))
    leg, t = r.mm("leg_m"), r.mm("thickness_m")
    r.prism("alu", [[0, 0], [leg, 0], [leg, t * .7], [leg - t * .3, t], [t * 1.6, t], [t * 1.17, t * 1.17], [t, t * 1.6], [t, leg - t * .3], [t * .7, leg], [0, leg]], z0, z1)


@draws("square_tube")
def _(r: Recipe) -> None:
    z0, z1 = standing(r.mm("length_m"))
    s, w = r.mm("size_m"), r.mm("wall_m")
    r.prism("alu", rounded(s, s, w * .8), z0, z1, [rounded(s - 2 * w, s - 2 * w, w * .3)], .15)


@draws("round_tube")
def _(r: Recipe) -> None:
    (R, i, h), _p = r.solid(0)
    r.tube("alu", R, i, -h / 2, h / 2, .25)


@draws("linear_shaft")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    r.rod("chrome", R, -h / 2, h / 2, R * .12)


@draws("din_rail")
def _(r: Recipe) -> None:
    z0, z1 = standing(r.mm("length_m"))
    w, d, t = r.mm("width_m") / 2, r.mm("depth_m"), 1.0
    inner = r.solid(0)[0][0] / 2
    section = [[-w, 0], [-inner + t, 0], [-inner + t, d - t], [inner - t, d - t], [inner - t, 0], [w, 0], [w, t], [inner, t], [inner, d], [-inner, d], [-inner, t], [-w, t]]
    r.prism("zinc", section, z0, z1, k=0)
    pitch = 25
    count = int((z1 - z0 - 10) / pitch)
    slot = [[x, z] for x, z in rounded(6.2, 15, 3.1)]
    face = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0]
    r.prism("glass", slot, -.02, .02, k=0, t=[[*face[:3], 0, *face[4:7], y, *face[8:11], (i - (count - 1) / 2) * pitch] for i in range(count) for y in (d, d - t)])


@draws("linear_rail")
def _(r: Recipe) -> None:
    spec = LINEAR_GUIDES[str(r.part.parameters["series"])]
    l, w, h, screw = r.mm("length_m"), spec["rail_w"] * 500, spec["rail_h"] * 500, spec["screw"] * 1000
    count, pitch = int(r.part.parameters["hole_count"]), 25.0
    xs = [(i - (count - 1) / 2) * pitch for i in range(count)]
    shelf = h - screw * .9
    side = [(-h, -w + .3), (-h + .3, -w), (h * .1, -w), (h * .32, -w * .84), (h * .54, -w)]
    # Lower body across y and z, pushed along x. The deck on top carries the counterbores.
    section = [[y, z] for z, y in side] + [[w, shelf], [-w, shelf]]
    low = [[y, z] for z, y in side if z < shelf]
    section = [*low, [-w, shelf], [w, shelf], *[[-y, z] for y, z in reversed(low)]]
    along = [0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0]
    r.prism("ground", section[::-1], -l / 2, l / 2, k=0, t=along)
    r.prism("ground", rounded(l, 2 * w, .2), shelf, h, [[x, 0, screw * .95] for x in xs], .25)
    r.lathe("glass", [(0, shelf + .02), (screw * .55, shelf + .02), (0, shelf + .03)], [at(x) for x in xs])


@draws("linear_carriage")
def _(r: Recipe) -> None:
    spec = LINEAR_GUIDES[str(r.part.parameters["series"])]
    (l, w, h), _p = r.solid(0)
    (cap, cw, ch), (cx, _y, _z) = r.solid(1)
    rail, screw = spec["rail_w"] * 500 + .3, r.solid(3)[0][0]
    bolts = [(s.transform.position_m[0] * 1000, s.transform.position_m[1] * 1000) for s in r.part.solids[3:7]]
    along, open_to = [0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0], h * .2
    deck = h / 2 - screw * 2

    def saddle(half: float, top: float, k: float) -> list[list[float]]:
        return [[-half, -h / 2 + .3], [-rail, -h / 2 + .3], [-rail, open_to - h * .15], [rail, open_to - h * .15], [rail, -h / 2 + .3], [half, -h / 2 + .3], [half, top - k], [half - k, top], [-half + k, top], [-half, top - k]]

    deck = max(deck, open_to)
    r.prism("ground", saddle(w / 2, deck, .1), -l / 2, l / 2, k=0, t=along)
    r.prism("ground", rounded(l, w, .4), deck, h / 2, [[x, y, screw] for x, y in bolts], .3)
    for s in (-1, 1):
        r.prism("blue" if "MGN" in str(r.part.parameters["series"]) else "plastic", saddle(cw / 2, ch / 2, .8), -cap / 2 + .5, cap / 2 - .3, k=.25, t=[*along[:3], s * cx, *along[4:]])
        r.text("etch", str(r.part.parameters["series"]), h * .16, onto("-y" if s < 0 else "y", 0, s * (w / 2 + .02), h * .2), wide=l * .4)
        r.prism("rubber", saddle(cw / 2 - .4, ch / 2 - .4, .8), -.45, .45, k=.1, t=[*along[:3], s * (cx + cap / 2 - .2), *along[4:]])


def climbing(r: Recipe, mat: str, form: list, lead: float, z0: float, z1: float, t: Any = None) -> None:
    """A lead screw thread: a true helix while that is affordable, rings when it is long."""
    r.add("thread", mat, t, f=form, pitch=lead, z=[z0, z1], h=int((z1 - z0) / lead <= 90))


@draws("lead_screw")
def _(r: Recipe) -> None:
    l, R, lead = r.mm("length_m") / 2, r.mm("diameter_m") / 2, r.mm("lead_m")
    low = R - min(lead, 2) * .5
    t = at(along="x")
    r.rod("stainless", low, -l, l, .2, t)
    climbing(r, "stainless", [[0, low], [.36, low], [.5, R], [.86, R]], lead, -l + .8, l - .8, t)


@draws("lead_screw_nut")
def _(r: Recipe) -> None:
    (R, bore, h), _p = r.solid(0)
    (F, _i, t), (_x, _y, z) = r.solid(1)
    r.prism("brass", circle(F, sides=64), z - t / 2, z + t / 2, [[0, 0, bore], *[[F * .72 * math.cos(a), F * .72 * math.sin(a), F * .155] for a in (k * math.pi / 2 for k in range(4))]], .3)
    r.tube("brass", R, bore, -h / 2, h / 2)
    r.add("thread", "brass", f=[[0, bore], [.36, bore], [.5, bore * .78], [.86, bore * .78]], pitch=2, z=[-h / 2 + .4, h / 2 - .4], inside=1)


@draws("ball_screw")
def _(r: Recipe) -> None:
    (R, _i, l), _p = r.solid(0)
    lead = r.mm("lead")
    deep, l = R * .16, l / 2
    end = min(12, l * .08)
    groove = [[.36 + .28 * k / 5, R - deep * math.sin(math.pi * k / 5)] for k in range(6)]
    r.rod("bright", R * .72, -l, -l + end + .5, .4)
    r.rod("bright", R * .72, l - end - .5, l, .4)
    r.rod("bright", R - deep, -l + end, l - end, .1)
    climbing(r, "bright", [[0, R], *groove], lead, -l + end, l - end)
    for s in (-1, 1):
        z = s * (l - end)
        r.tube("bright", R, R * .5, min(z, z - s * .05), max(z, z - s * .05), 0)


@draws("ball_screw_nut")
def _(r: Recipe) -> None:
    (R, bore, h), _p = r.solid(0)
    (F, _i, t), (_x, _y, z) = r.solid(1)
    holes = [[(R + F) / 2 * math.cos(a), (R + F) / 2 * math.sin(a), (F - R) * .22] for a in (math.radians(d) for d in (-30, 0, 30, 150, 180, 210))]
    flat = [[max(-F * 2, min(F * 2, x)), max(-R * 1.18, min(R * 1.18, y))] for x, y in circle(F, sides=72)]
    r.prism("ground", flat, z - t / 2, z + t / 2, [[0, 0, bore + .6], *holes], .4)
    r.tube("ground", R, bore + .6, z + t / 2 - .1, h / 2, .5)
    r.tube("white", bore + .6, bore + .05, h / 2 - 2, h / 2 - .3)
    r.rod("brass", 1.6, 0, 1, .3, at(0, R * 1.1, z, "y"))


# ------------------------------------------------------------------ plates and brackets
@draws("custom_plate")
def _(r: Recipe) -> None:
    holes = r.part.parameters.get("holes") or []
    if r.part.parameters.get("slot_count") or len(holes) != r.part.parameters["hole_count"]:
        raise KeyError("slots")
    w, d, t = r.mm("width_m"), r.mm("depth_m"), r.mm("thickness_m")
    r.prism(surface(r.part.material, "#B8C0C9"), rounded(w, d, .5), -t / 2, t / 2, [[h["x_m"] * 1000, h["y_m"] * 1000, h["diameter_m"] * 500] for h in holes], min(.4, t * .1))


@draws("joining_plate")
def _(r: Recipe) -> None:
    size = TSLOT_PROFILES[str(r.part.parameters["profile"])]["size"] * 1000
    t, hole, shape = r.mm("thickness_m") / 2, r.mm("hole_diameter_m") / 2, r.part.parameters["shape"]
    low, high = bounds(r.part)
    h, c = size / 2, size * .08
    if shape == "L":
        spots = [(0, 0), (size, 0), (0, size)]
        outline = [[-h + c, -h], [high[0] - c, -h], [high[0], -h + c], [high[0], h - c], [high[0] - c, h], [h, h], [h, high[1] - c], [h - c, high[1]], [-h + c, high[1]], [-h, high[1] - c], [-h, -h + c]]
    else:
        spots = [(k * size, 0) for k in (-1.5, -.5, .5, 1.5)] + ([] if shape == "straight" else [(0, size)])
        outline = [[low[0], -h], [high[0], -h], [high[0], h]]
        if shape != "straight":
            outline += [[h, h], [h, high[1]], [-h, high[1]], [-h, h]]
        outline += [[low[0], h]]
    r.prism("alu", outline, -t, t, [[x, y, hole] for x, y in spots], .35)


def nema_holes(r: Recipe, pilot: float, screw: float, pitch: float) -> list[list[float]]:
    return [[0, 0, pilot / 2], *[[x * pitch / 2, y * pitch / 2, screw / 2] for x in (-1, 1) for y in (-1, 1)]]


@draws("motor_mount_plate")
def _(r: Recipe) -> None:
    (w, h, t), _p = r.solid(0)
    if "pilot_hole_diameter_m" in r.part.parameters:  # The printed one.
        pitch = NEMA_FRAMES[str(r.part.parameters["frame"])]["bolt"] * 1000
        (R, i, high), (_x, _y, z) = r.solid(1)
        r.prism("print", rounded(w, h, 3), -t / 2, t / 2, nema_holes(r, i * 2, r.mm("fastener_hole_diameter_m"), pitch), .4)
        r.tube("darkprint", min(R, pitch * .7 - 2), i, t / 2 - .1, z + high / 2)
        return
    size = TSLOT_PROFILES[str(r.part.parameters["profile"])]["size"] * 1000
    x, screw = w / 2 - size / 2, r.mm("screw_clearance_m")
    slot = rounded(5.5, size * .9, 2.7)
    slots = [[[u + s * x, v] for u, v in slot] for s in (-1, 1)]
    r.prism("alu", rounded(w, h, 2.5), -t / 2, t / 2, [*nema_holes(r, r.mm("pilot_diameter_m"), screw, r.mm("bolt_square_m")), *slots], .4)


@draws("corner_bracket")
def _(r: Recipe) -> None:
    s, t = r.mm("size_m"), r.mm("thickness_m")
    hole, y0 = s * .1375, r.solid(1)[1][1]
    low, high = bounds(r.part)
    free = high[1] if high[1] - y0 > y0 - low[1] else low[1]
    r.prism("cast", rounded(s, s, 1, 0, (low[1] + high[1]) / 2), 0, t, [[0, (free + y0) / 2, hole]], .3)
    wall = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0]
    r.prism("cast", rounded(s, s, 1, 0, s / 2), -t / 2, t / 2, [[0, s / 2 + t / 2, hole]], .3, t=[*wall[:7], y0, *wall[8:]])
    rib = [[y0, t * .5], [free + (1 if free < y0 else -1), t * .5], [y0, s - 1.5]]
    for side in (-1, 1):
        r.prism("cast", rib, -t * .22, t * .22, k=0, t=[0, 0, 1, side * (s / 2 - t * .25), 1, 0, 0, 0, 0, 1, 0, 0])


@draws("corner_cube")
def _(r: Recipe) -> None:
    s = r.mm("size_m")
    r.box("cast", (s, s, s), k=.7)
    face = [(0, 0), (s * .22, 0), (s * .22, .04), (0, .04)]
    r.lathe("glass", face, [at(0, 0, s / 2, "z"), at(s / 2, 0, 0, "x"), at(0, s / 2, 0, "y")])
    r.lathe("steel", [(s * .22, 0), (s * .27, 0), (s * .26, .12), (s * .22, .12)], [at(0, 0, s / 2, "z"), at(s / 2, 0, 0, "x"), at(0, s / 2, 0, "y")])


@draws("linkage_bar")
def _(r: Recipe) -> None:
    l, w, t = r.mm("length_m"), r.mm("width_m"), r.mm("thickness_m") / 2
    ends = [p for p in r.part.ports if p.kind in {"bore", "clearance_hole"}]
    spots = [[p.transform.position_m[0] * 1000, p.transform.position_m[1] * 1000, float(p.parameters.get("diameter_m", w * .0004)) * 500] for p in ends]
    r.prism("alu", rounded(l, w, w * .499, steps=14), -t, t, spots or [[s * (l - w) / 2, 0, w * .22] for s in (-1, 1)], .6)


@draws("panel")
def _(r: Recipe) -> None:
    r.box(surface(r.part.material, r.part.solids[0].color_hex), r.solid(0)[0], k=.5)


@draws("corner_gusset")
def _(r: Recipe) -> None:
    leg, t, hole = r.mm("leg_m"), r.mm("thickness_m"), r.mm("fastener_hole_diameter_m") / 2
    w = r.solid(0)[0][1]
    x = leg * .62
    r.prism("print", rounded(leg, w, 2, leg / 2), 0, t, [[x, 0, hole]], .4)
    r.prism("print", rounded(leg, w, 2, leg / 2), 0, t, [[x, 0, hole]], .4, t=[0, 0, 1, 0, 0, -1, 0, 0, 1, 0, 0, 0])
    end = leg - t - 1
    for side in (-1, 1):
        r.prism("darkprint", [[t * .8, t * .8], [t + end, t * .8], [t * .8, t + end]], -t * .25, t * .25, k=.2, t=[1, 0, 0, 0, 0, 0, -1, side * (w / 2 - t * .3), 0, 1, 0, 0])


@draws("cable_clip")
def _(r: Recipe) -> None:
    (R, i, h), (_x, _y, z) = r.solid(0)
    (w, d, t), _q = r.solid(1)
    a0 = .5
    arc = [math.pi / 2 + a0 + k / 40 * (TAU - 2 * a0) for k in range(41)]
    c = [[R * math.cos(a), z + R * math.sin(a)] for a in arc] + [[i * math.cos(a), z + i * math.sin(a)] for a in reversed(arc)]
    r.prism("print", c, -h / 2, h / 2, k=.3, t=[1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0])
    r.prism("print", rounded(w, d, 1.5), 0, t, k=.3)


@draws("foot_pad")
def _(r: Recipe) -> None:
    s = r.part.solids[0]
    R, top, h = s.radius_m * 1000, s.top_radius_m * 1000, s.height_m * 1000
    r.lathe("rubber", [(0, 0), (R - 1, 0), (R, 1), (R, h * .35), (top + 1, h - .6), (top, h), (0, h)])
    r.box("darkprint", *r.solid(1), k=.8)


@draws("o_ring")
def _(r: Recipe) -> None:
    c, mid = r.mm("section_m") / 2, r.mm("id_m") / 2 + r.mm("section_m") / 2
    r.lathe("rubber", [(mid + c * math.cos(k / 24 * TAU), c * math.sin(k / 24 * TAU)) for k in range(24)], soft=True)


# ------------------------------------------------------------------ motors and drives
def can_screws(r: Recipe, count: int, radius: float, z: float, d: float) -> None:
    r.screws(d, [(radius * math.cos(k / count * TAU), radius * math.sin(k / count * TAU)) for k in range(count)], z)


@draws("stepper_motor")
def _(r: Recipe) -> None:
    frame, body, bolt = r.mm("frame_size_m"), r.mm("body_length_m") / 2, r.mm("bolt_square_m", 0) or r.solid(6)[1][0] * 2
    (boss, _i, bh), (_x, _y, bz) = r.solid(4)
    (shaft, _j, sh), (_x, _y, sz) = r.solid(5)
    cap, hole = frame * .1, r.solid(6)[0][0] * .75
    bolt = abs(r.solid(6)[1][0]) * 2
    cut = frame * .1

    def plate(size: float, c: float) -> list[list[float]]:
        s = size / 2
        return [[s, -s + c], [s, s - c], [s - c, s], [-s + c, s], [-s, s - c], [-s, -s + c], [-s + c, -s], [s - c, -s]]

    corners = [[x * bolt / 2, y * bolt / 2, hole] for x in (-1, 1) for y in (-1, 1)]
    r.prism("alu", plate(frame, cut), body - cap, body, corners, .35)
    r.prism("alu", plate(frame, cut), -body, -body + cap, corners, .35)
    # The lamination stack, with its fine ribs.
    sheets = max(6, min(18, int((2 * body - 2 * cap) / 2)))
    step = (2 * body - 2 * cap) / sheets
    r.prism("blackalu", plate(frame * .985, cut * 1.7), 0, step * .94, k=step * .12, t=[at(z=-body + cap + i * step) for i in range(sheets)])
    r.lathe("glass", [(0, 0), (hole, 0), (0, .02)], [at(x, y, body - 3) for x, y, _h in corners])
    r.tube("alu", boss, shaft * 1.9, body - .1, bz + bh / 2)
    r.tube("bright", shaft * 1.9, shaft * 1.05, body - .1, bz + bh / 2 - .5)
    top = sz + sh / 2
    # A shaft with a flat.
    d = [[shaft * math.cos(a), shaft * math.sin(a)] for a in (.45 + k / 40 * (TAU - .9) for k in range(41))]
    base = bz + bh / 2
    r.rod("bright", shaft, base - 1, base + (top - base) * .25, .05)
    r.prism("bright", d, base + (top - base) * .25, top, k=shaft * .12)
    y = frame / 2
    r.box("white", (frame * .38, frame * .14, cap * 1.3), (0, -y - frame * .05, -body + cap * .8), k=.4)
    r.box("glass", (frame * .32, .3, cap * .8), (0, -y - frame * .12, -body + cap * .8), 0)
    r.box("gold", (.5, .2, .5), k=0, t=[at((i - 1.5) * frame * .07, -y - frame * .12 - .1, -body + cap * .8) for i in range(4)])
    # A label on two sides, with what the catalogue knows.
    holding = r.part.parameters.get("holding_nm")
    for turn in ("x", "-x"):
        far = (y * .985 + .05) * (1 if turn == "x" else -1)
        lw, lh = frame * .62, (body - cap) * 1.2
        r.box("label", (lw, lh, .1), k=0, t=onto(turn, far, 0, 0))
        here = onto(turn, far + math.copysign(.06, far), 0, 0)
        r.text("sleeve", str(r.part.parameters.get("frame", "")), lh * .22, moved(here, 0, lh * .22), wide=lw * .8)
        r.text("sleeve", "STEPPER MOTOR", lh * .1, moved(here, 0, -lh * .05), wide=lw * .8)
        r.text("sleeve", f"{figure(holding)} NM  {figure(2 * body)} MM" if holding else "", lh * .13, moved(here, 0, -lh * .28), wide=lw * .8)
    (boot, _i, long), (x, y, z) = r.solid(3)
    r.rod("rubber", boot, z - long / 2, z + long / 2, .5, at(x, y))


@draws("brushless_motor", "frameless_bldc")
def _(r: Recipe) -> None:
    if r.part.parameters.get("builder") == "frameless_bldc" or r.part.parameters.get("topology") == "frameless":
        return frameless(r)
    (R, _i, h), (_x, _y, z) = r.solid(0)
    (wR, _j, wh), (_x, _y, wz) = r.solid(1)
    (bR, _k, bh), (_x, _y, bz) = r.solid(2)
    (s, _l, sh), (_x, _y, sz) = r.solid(3)
    top, low, wall = z + h / 2, z - h / 2, R * .07
    lid = top - min(h * .16, R * .3)
    r.lathe("blackalu", [(R - wall, low), (R - .2, low), (R, low + .3), (R, lid), (R * .93, top - .4), (R * .9, top), (R * .74, top), (R * .74, top - 2), (R - wall, lid - 1)])
    r.tube("copper", R * 1.002, R * .99, low + 1.4, low + 2.2, 0)
    # The spider: spokes that also blow air through the windings.
    spoke = [[R * .24, -R * .07], [R * .8, -R * .1], [R * .8, R * .1], [R * .24, R * .07]]
    r.prism("blackalu", spoke, top - R * .22, top - .3, k=.3, t=[at(turn=i / 6 * TAU) for i in range(6)])
    r.tube("blackalu", R * .32, s, top - R * .3, top + .6)
    can_screws(r, 4, R * .22, top + .4, max(1.2, R * .07))
    # Stator teeth wound with copper, seen from below.
    count, half = 12, (lid - 2 - (wz - wh / 2)) / 2
    mid = (lid - 2 + wz - wh / 2) / 2
    r.tube("iron", R - wall - .5, R * .36, mid - half * .82, mid + half * .82, .2)
    width = TAU * R * .62 / count * .74
    turns = max(4, min(9, int(half / 1.2)))
    loop = rounded(width, half * 1.9, width * .4, steps=3)
    path = [[(R * .5 + (R * .34) * (k / turns)), y, zz + mid] for k in range(1) for y, zz in loop]
    r.wire("copper", path, max(.5, R * .17 / turns), True, [
        [math.cos(a), -math.sin(a), 0, off * math.cos(a), math.sin(a), math.cos(a), 0, off * math.sin(a), 0, 0, 1, 0]
        for a in (i / count * TAU for i in range(count)) for off in (R * .3 * k / turns for k in range(turns))])
    r.box("magnet", (wall * .6, TAU * R / 14 * .7, h * .5), (R - wall * 1.3, 0, low + h * .28), k=.2, t=[at(turn=i / 14 * TAU) for i in range(14)])
    base = bz - bh / 2
    r.lathe("blackalu", [(s * 1.6, base), (bR - .5, base), (bR, base + .5), (bR, base + bh * .5), (bR * .55, base + bh * .8), (bR * .42, wz + wh / 2), (s * 1.6, wz + wh / 2)])
    r.lathe("glass", [(0, 0), (max(1, bR * .08), 0), (0, .02)], [at(bR * .62 * math.cos(a), bR * .62 * math.sin(a), base - .01, "-z") for a in (k * math.pi / 2 for k in range(4))])
    r.rod("bright", s, base + 1, sz + sh / 2 - 6, .1)
    r.thread("bright", 2 * s, sz - sh / 2, sz + sh / 2, t=at(0, 0, 2 * sz, "-z"))
    (wr, _m, wl), (wx, _y, wzz) = r.solid(4)
    step = abs(r.solid(5)[1][1] - r.solid(4)[1][1])
    r.leads(["yellow", "wireblack", "red"], wr, (-bR * .8, 0, wzz), step, wl * .5 - wx - bR * .8, -1)


def frameless(r: Recipe) -> None:
    (R, Ri, h), _p = r.solid(0)
    (_w, wi, wh), _q = r.solid(1)
    (M, Mi, mh), _s = r.solid(2)
    count, yoke = 24, Ri + (R - Ri) * .45
    tooth = TAU / count
    face, slot = wi + .2, .2
    outline = []
    for a, x in ((-.5 + slot * .4, yoke), (-.24, yoke), (-.24, face + 1.4), (-.43, face + .8), (-.43, face), (0, face), (.43, face), (.43, face + .8), (.24, face + 1.4), (.24, yoke)):
        outline.append([x * math.cos(a * tooth), x * math.sin(a * tooth)])
    inner = [[p[0] * math.cos(i * tooth) - p[1] * math.sin(i * tooth), p[0] * math.sin(i * tooth) + p[1] * math.cos(i * tooth)] for i in range(count) for p in outline]
    sheets = max(4, min(14, int(h / 1.6)))
    step = h * .8 / sheets
    r.prism("iron", circle(R, sides=96), -h * .4, h * .4, [inner], .1)
    r.lathe("iron", [(R - .1, 0), (R + .02, 0), (R + .02, step * .55), (R - .1, step * .55)], [at(z=-h * .4 + step * (i + .2)) for i in range(sheets)])
    mid, half = (yoke + face + 1.4) / 2, (yoke - face - 1.4) / 2
    wide = mid * tooth * .33
    loop = rounded(2 * wide, h * .8 + 3.2, wide * .7, steps=3)
    layers = max(2, min(5, int(half / .55)))
    wire = half / layers * .95
    r.wire("copper", [[0, y, z] for y, z in loop], wire, True, [[math.cos(a), -math.sin(a), 0, x * math.cos(a), math.sin(a), math.cos(a), 0, x * math.sin(a), 0, 0, 1, 0] for a in (i * tooth for i in range(count)) for x in (mid - half + (2 * k + 1) * half / layers for k in range(layers))])
    poles = 2 * int(r.part.parameters.get("pole_pairs", 14))
    r.tube("iron", M * .92, Mi, -mh / 2, mh / 2)
    gap = TAU / poles
    pole = [[x * math.cos(a), x * math.sin(a)] for a, x in [(-gap * .44 + k / 5 * gap * .88, M) for k in range(6)] + [(gap * .44 - k / 5 * gap * .88, M * .915) for k in range(6)]]
    r.prism("magnet", pole, -mh * .46, mh * .46, k=.25, t=[at(turn=i * gap) for i in range(poles)])


@draws("gear_motor")
def _(r: Recipe) -> None:
    (R, _i, h), (_x, _y, z) = r.solid(0)
    (G, _j, gh), (_x, _y, gz) = r.solid(1)
    (s, _k, sh), (_x, _y, sz) = r.solid(2)
    low, joint, top = z - h / 2, z + h / 2, gz + gh / 2
    r.lathe("zinc", [(0, low + 1), (R * .82, low + 1), (R * .9, low + 1.6), (R * .93, low + 3), (R * .93, joint), (0, joint)], soft=True)
    r.rod("white", R * .7, low + .3, low + 1.1, .2)
    r.tube("steel", R, R * .9, joint - 1.6, joint + 1.2, .3)
    r.rod("steel", G, joint + 1.2, top - 2, .1)
    r.rod("alu", R, top - 2.2, top, .4)
    r.rod("brass", s * 1.9, top - .1, top + 1.2, .3)
    d = [[s * math.cos(a), s * math.sin(a)] for a in (.5 + k / 36 * (TAU - 1) for k in range(37))]
    r.prism("bright", d, top, sz + sh / 2, k=s * .12)
    can_screws(r, 2, R * .66, top - .05, 1.6)
    for y in (-1, 1):
        r.box("brass", (2.4, .5, 4.5), (0, y * R * .5, low + .2 - 1.8), .1)


@draws("planetary_gearhead")
def _(r: Recipe) -> None:
    (R, _i, h), (_x, _y, z) = r.solid(0)
    (F, _j, fh), (_x, _y, fz) = r.solid(1)
    (s, _k, sh), (_x, _y, sz) = r.solid(2)
    (w, _w, t), (_x, _y, pz) = r.solid(3)
    top = fz + fh / 2
    pitch = NEMA_FRAMES.get(str(r.part.parameters["frame"]), {}).get("bolt", w * .00073) * 1000
    r.prism("alu", rounded(w, w, w * .1), pz - t / 2, pz + t / 2, [[x * pitch / 2, y * pitch / 2, w * .04] for x in (-1, 1) for y in (-1, 1)], .4)
    r.lathe("alu", [(0, 0), (R, 0), (R, h * .22), (R * .985, h * .22), (R * .985, h * .25), (R, h * .25), (R, h * .74), (R * .985, h * .74), (R * .985, h * .77), (R, h * .77), (R, z + h / 2 - .5), (R - .5, z + h / 2), (0, z + h / 2)])
    r.rod("alu", F, z + h / 2 - .1, top, .5)
    r.lathe("steel", [(s * 1.02, top - .1), (s * 2, top - .1), (s * 2, top + .25), (s * 1.02, top + .25)])
    r.rod("bright", s, top - 1, sz + sh / 2, s * .12)
    r.box("steel", (sh * .55, s * .55, s * .5), (0, 0, 0), .3, [0, 0, -1, s * .95, 0, 1, 0, 0, 1, 0, 0, sz + sh * .12])
    can_screws(r, 4, F * .74, top - .05, max(1.6, F * .1))
    for angle in (-.8, -.8 + math.pi):
        r.text("etch", f"{figure(r.part.parameters['ratio'])}:1", h * .16, beside_shaft(angle, h * .52, level=True), roll=R + .03)
        r.text("etch", str(r.part.parameters["frame"]), h * .08, beside_shaft(angle, h * .36, level=True), roll=R + .03)


@draws("strain_wave_gearset")
def _(r: Recipe) -> None:
    (R, Ri, h), _p = r.solid(0)
    (F, Fi, fh), _q = r.solid(1)
    (W, Wi, wh), _s = r.solid(2)
    (H, Hi, hh), _u = r.solid(3)
    n = 80
    inner = [[x * math.cos(a), x * math.sin(a)] for i in range(n) for a, x in ((i / n * TAU, Ri), ((i + .5) / n * TAU, Ri + .9))]
    for angle in (-.8, -.8 + math.pi):
        r.text("etch", f"{figure(r.part.parameters['ratio'])}:1", h * .26, beside_shaft(angle, 0, level=True), roll=R + .03)
    r.prism("steel", circle(R, sides=96), -h / 2, h / 2, [inner, *[[R * .9 * math.cos(a), R * .9 * math.sin(a), R * .04] for a in (k / 8 * TAU for k in range(8))]], .4)
    spline = [[x * math.cos(a / n * TAU), x * math.sin(a / n * TAU)] for a, x in ((0, F + .5), (.5, F - .3))]
    r.prism("bright", spline, -fh / 2, fh * .2, [[0, 0, F - 1.6]], 0, n)
    r.lathe("bright", [(F - 1.6, fh * .2), (F - .3, fh * .2), (F - .8, fh * .42), (F - 2.4, fh / 2), (Fi, fh / 2), (Fi, fh * .42), (F - 2.4, fh * .42)], soft=True)
    size, mid, _h = races(r, Wi, W, wh * .5)
    r.balls(size, mid)
    r.tube("alu", Wi, Hi, -hh * .3, hh * .3)
    can_screws(r, 6, (Wi + Hi) / 2, hh * .3, max(1.4, (Wi - Hi) * .3))


@draws("cycloidal_reducer")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    bore = r.solid(1)[0][0]
    (F, _j, fh), (_x, _y, fz) = r.solid(2)
    H = h / 2
    r.lathe("blackalu", [(bore, -H), (R - 1, -H), (R, -H + 1), (R, -H * .2), (R * .985, -H * .2), (R * .985, -H * .12), (R, -H * .12), (R, H - 1), (R - 1, H), (F + .4, H), (F + .4, H - 2), (bore, H - 2)])
    r.tube("alu", F, bore, H - 2, fz + fh / 2, .6)
    can_screws(r, 8, (F + bore) / 2, fz + fh / 2, max(2, (F - bore) * .24))
    can_screws(r, 12, (F + R) / 2, H, max(2, (R - F) * .16))
    for angle in (-.8, -.8 + math.pi):
        r.text("silk", f"{figure(r.part.parameters['ratio'])}:1", h * .24, beside_shaft(angle, H * .4, level=True), roll=R + .03)


@draws("holding_brake")
def _(r: Recipe) -> None:
    (R, i, h), _p = r.solid(0)
    H = h / 2
    r.lathe("blackalu", [(i, -H), (R - .6, -H), (R, -H + .6), (R, H * .45), (i, H * .45)])
    r.tube("copper", R * .72, i + 2, H * .3, H * .5)
    r.tube("iron", R * .97, i, H * .52, H * .72)
    r.tube("rubber", R * .93, i, H * .73, H * .84)
    r.tube("steel", R * .97, i, H * .85, H)
    r.screws(2.4, [(R * .8 * math.cos(a), R * .8 * math.sin(a)) for a in (k / 3 * TAU for k in range(3))], H)
    r.leads(["red", "wireblack"], .7, (R * .95, 0, -H * .4), 2, 16, 1)


@draws("flexible_coupling")
def _(r: Recipe) -> None:
    R, h = r.mm("outer_diameter_m") / 2, r.mm("length_m") / 2
    a, b = r.mm("bore_a_m") / 2, r.mm("bore_b_m") / 2
    inner = max(a, b)
    end = h * .46
    for s, bore in ((-1, a), (1, b)):
        low, high = sorted((s * h, s * end))
        r.tube("alu", R, bore, low, high, .4)
        r.lathe("black", [(0, 0), (1.5, 0), (1.5, .3), (.9, .3), (.9, -.8), (0, -.8)], [at(R - .2, 0, s * (h + end) / 2, "x"), at(0, R - .2, s * (h + end) / 2, "y")])
    # The helical beam cut between the hubs.
    pitch = 2 * end / 3
    r.add("thread", "alu", f=[[0, R], [.72, R], [.74, inner + .3], [.98, inner + .3]], pitch=pitch, z=[-end, end], h=1)
    r.tube("black", inner + .35, inner, -end, end, 0)


@draws("rod_end")
def _(r: Recipe) -> None:
    (R, bore, w), _p = r.solid(0)
    race = r.solid(1)[0]
    (s, _i, sh), (_x, _y, sz) = r.solid(2)
    t = at(along="y")
    b = max(race[0], bore * 1.45)
    half = r.solid(1)[0][2] / 2
    r.lathe("zinc", [(b * .98, -half * .8), (R - 1, -half * .8), (R, -half * .5), (R, half * .5), (R - 1, half * .8), (b * .98, half * .8), (b * 1.06, 0)], t)
    flat = w / 2
    arc = [math.asin(flat / math.hypot(flat, bore)) * (k / 6 - 1) for k in range(13)]
    ball = math.hypot(flat, bore)
    r.lathe("chrome", [(bore, -flat), *[(ball * math.cos(a), ball * math.sin(a)) for a in arc], (bore, flat)], t, soft=True)
    low = sz - sh / 2
    neck = -R * .85
    r.thread("zinc", 2 * s, low, neck - s * .8)
    r.lathe("zinc", [(0, neck - s * .8), (s * 1.02, neck - s * .8), (s * 1.25, neck), (s * 1.1, neck + R * .25), (0, neck + R * .25)], soft=True)


# ------------------------------------------------------------------ electronics
def board(r: Recipe, size: Any, c: Any, mat: str = "pcb", hole: float = 1.6, inset: float = 3.5) -> float:
    """A circuit board with plated mounting holes. Gives the height of its top face."""
    w, d, t = size
    x, y, z = c
    inset = min(inset, w * .12, d * .12) if min(w, d) < 40 else inset
    hole = min(hole, inset * .55)
    spots = [(x + a * (w / 2 - inset), y + b * (d / 2 - inset)) for a in (-1, 1) for b in (-1, 1)]
    r.prism(mat, rounded(w, d, min(2.5, inset * .7), x, y), z - t / 2, z + t / 2, [[a, b, hole] for a, b in spots], .08)
    r.tube("gold", hole * 1.7, hole, -t / 2 - .03, t / 2 + .03, .01, [at(a, b, z) for a, b in spots])
    return z + t / 2


Room = tuple[float, float, float, float]


def footprints(r: Recipe, z: float) -> list[Room]:
    """What already stands on the face at height z, as rectangles seen from above."""
    rooms = []
    for s in r.steps:
        if s["o"] == "box":
            points = [[c + a * h for c, h, a in zip(s["c"], s["h"], (i, j, k), strict=True)] for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
        elif s["o"] in {"lathe", "turn"}:
            points = [[a * q, b * q, h] for q, h in s["p"] for a, b in ((1, 1), (-1, -1))]
        elif s["o"] == "prism":
            points = [[*q, h] for q in s["p"] for h in s["z"]]
        elif s["o"] == "ink":
            points = [[*q, 0] for line in s["l"] for q in line]
        elif s["o"] == "text":
            half = min(len(s["s"]) * s["h"] * .5, s["wide"] / 2 or math.inf)
            points = [[i * half, j * s["h"] * .7, 0] for i in (-1, 1) for j in (-1, 1)]
        else:
            continue
        for m in s.get("t") or [at()]:
            put = [[sum(m[i * 4 + j] * p[j] for j in range(3)) + m[i * 4 + 3] for i in range(3)] for p in points]
            if max(p[2] for p in put) > z + .02 and min(p[2] for p in put) < z + 6:
                rooms.append((min(p[0] for p in put), max(p[0] for p in put), min(p[1] for p in put), max(p[1] for p in put)))
    return rooms


def populate(r: Recipe, w: float, d: float, z: float, name: str, mask: str, x: float = 0, y: float = 0) -> None:
    """Fills the free room of a board with small chips, rows of resistors, copper runs and printed names.

    The layout is illustrative: the same every time, and never on top of what the part really has.
    """
    luck, taken = random.Random(name), [(a - .5, b + .5, c - .5, e + .5) for a, b, c, e in footprints(r, z)]
    fine = .62 if min(w, d) < 26 else .8 if min(w, d) < 45 else 1.0
    left, right, low, high = x - w / 2 + .9, x + w / 2 - .9, y - d / 2 + .9, y + d / 2 - .9
    blocked = list(taken)

    def free(room: Room, among: list[Room]) -> bool:
        a, b, c, e = room
        return a >= left and b <= right and c >= low and e <= high and not any(a < q and b > p and c < t and e > s for p, q, s, t in among)

    def spot(wide: float, deep: float, among: list[Room], tries: int = 60) -> tuple[float, float] | None:
        for _ in range(tries):
            px, py = round(luck.uniform(left, right) * 2) / 2, round(luck.uniform(low, high) * 2) / 2
            if free((px - wide / 2, px + wide / 2, py - deep / 2, py + deep / 2), among):
                return px, py
        return None

    def named(text: str, px: float, py: float) -> None:
        size = .95 * fine
        room = (px - len(text) * size * .42, px + len(text) * size * .42, py - size * .6, py + size * .6)
        if free(room, blocked):
            blocked.append(room)
            r.text("silk", text, size, at(px, py, z + .03))

    area, count = w * d / fine ** 2, {}

    def number(letter: str) -> str:
        count[letter] = count.get(letter, 0) + 1
        return f"{letter}{count[letter]}"

    frames: list[list[list[float]]] = []
    # The larger things first, each inside its printed frame.
    kinds = [("U", 5.0, 4.0, 1.45), ("L", 4.4, 4.4, 2.4), ("Y", 3.2, 2.5, .8), ("Q", 2.9, 1.3, 1.0), ("C", 3.5, 2.8, 1.9), ("U", 3.0, 3.0, .9), ("D", 2.6, 1.5, 1.0), ("Q", 2.9, 1.3, 1.0)]
    for letter, a, b, tall in (kinds * 3)[:max(2, min(16, int(area / 210)))]:
        a, b, tall = a * fine, b * fine, tall * fine
        found = spot(a + 2.2 * fine, b + 2.6 * fine, blocked)
        if not found:
            continue
        px, py = found
        blocked.append((px - a / 2 - .9 * fine, px + a / 2 + .9 * fine, py - b / 2 - 1.1 * fine, py + b / 2 + 1.1 * fine))
        here = (px, py, z + tall / 2 + .06)
        if letter == "U":
            r.chip((a, b, tall), here, 4 if a > b else 5)
            r.ink("print1", [disc(px - a * .36, py - b * .3, .16 * fine)], .3 * fine, at(z=z + tall + .08))
        elif letter == "Q":
            r.box("chip", (a, b, tall), here, .1)
            r.box("tin", (.4 * fine, .7 * fine, .25), k=.03, t=[at(px + q * fine, py + s * (b / 2 + .25 * fine), z + .15) for q, s in ((-.95, -1), (.95, -1), (0, 1))])
        elif letter == "L":
            r.box("ferrite", (a, b, tall), here, .35 * fine)
            r.box("tin", (.5 * fine, b * .5, .4), k=.05, t=[at(px + s * (a / 2 + .05), py, z + .2) for s in (-1, 1)])
        elif letter == "Y":
            r.box("tin", (a, b, tall), here, .22 * fine)
        else:
            r.box("tantalum" if letter == "C" else "chip", (a, b, tall), here, .15 * fine)
            r.box("print1", (a * .14, b * .96, .02), (px - a * .32, py, z + tall + .06), 0)
            r.box("tin", (.45 * fine, b * .7, tall * .4), k=.05, t=[at(px + s * (a / 2 + .05), py, z + tall * .2) for s in (-1, 1)])
        e, f = a / 2 + .55 * fine, b / 2 + (.95 if letter in "UQ" else .4) * fine
        frames += [[[px - e, py + s * f * .4], [px - e, py + s * f], [px + e, py + s * f], [px + e, py + s * f * .4]] for s in (-1, 1)]
        named(number(letter), px, py + f + .8 * fine)
    # Resistors and capacitors stand in tidy rows, as a machine places them.
    long, deep, tall, pitch = 1.6 * fine, .8 * fine, .5 * fine, 1.55 * fine
    bodies: dict[str, list[Move]] = {"resistor": [], "ceramic": [], "light": []}
    for _ in range(max(4, min(30, int(area / 95)))):
        n, turned = luck.randint(1, 6), luck.random() < .5
        wide, tallness = (n * pitch, long + .7 * fine) if turned else (long + .7 * fine, n * pitch)
        found = spot(wide, tallness, blocked, 25)
        if not found:
            continue
        px, py = found
        blocked.append((px - wide / 2, px + wide / 2, py - tallness / 2, py + tallness / 2))
        kind = luck.choice(("resistor", "resistor", "ceramic", "ceramic", "ceramic", "light" if n < 3 else "resistor"))
        for i in range(n):
            off = (i - (n - 1) / 2) * pitch
            bodies[kind].append(at(px + (off if turned else 0), py + (0 if turned else off), z, turn=math.pi / 2 if turned else 0))
        named(number({"resistor": "R", "ceramic": "C", "light": "D"}[kind]), px, py + tallness / 2 + .65 * fine)
    for kind, spots in bodies.items():
        if spots:
            r.box(kind, (long * .7, deep, tall), (0, 0, tall / 2 + .02), .03, spots)
            r.box("tin", (long * .2, deep * 1.03, tall * 1.05), (-long * .42, 0, tall / 2 + .02), .04, spots)
            r.box("tin", (long * .2, deep * 1.03, tall * 1.05), (long * .42, 0, tall / 2 + .02), .04, spots)
    if frames:
        r.ink("silk", frames, .16 * fine, at(z=z + .03))
    # Copper runs in bundles: straight, a bend of 45 degrees, straight again, down through a hole.
    runs: list[list[list[float]]] = []
    holes: list[list[list[float]]] = []
    lanes = [q for q in taken if q[1] - q[0] < 9 and q[3] - q[2] < 9]
    for _ in range(max(6, min(60, int(area / 60)))):
        n, step = luck.randint(2, 7), .5 * fine
        px, py, way, bend = luck.uniform(left, right), luck.uniform(low, high), luck.randrange(4), luck.choice((-1, 1))
        path, a = [[px, py]], way * math.pi / 2
        for size, turn in ((luck.uniform(3, w * .22), 0), (luck.uniform(1.5, 6), bend * math.pi / 4), (luck.uniform(3, w * .2), 0)):
            path.append([path[-1][0] + size * math.cos(a + turn), path[-1][1] + size * math.sin(a + turn)])
        bundle = [beside(path, (i - (n - 1) / 2) * step) for i in range(n)]
        half = n * step / 2 + .3
        rooms = [(min(p[0], q[0]) - half * .6, max(p[0], q[0]) + half * .6, min(p[1], q[1]) - half * .6, max(p[1], q[1]) + half * .6) for p, q in itertools.pairwise(path)]
        if all(free(room, lanes) for room in rooms) and all(left < p[0] < right and low < p[1] < high for line in bundle for p in line):
            lanes += rooms
            runs += bundle
            holes += [disc(line[-1][0], line[-1][1], .26 * fine) for line in bundle[::2]]
    if runs:
        r.ink(mask + "run", runs, .2 * fine, at(z=z + .015))
        r.ink("gold", holes, .2 * fine, at(z=z + .025))


def disc(x: float, y: float, radius: float) -> list[list[float]]:
    """A small closed ring of eight corners, to draw with `ink`."""
    return [[x + radius * math.cos(i / 8 * TAU), y + radius * math.sin(i / 8 * TAU)] for i in range(9)]


def beside(path: list[list[float]], off: float) -> list[list[float]]:
    """The same line, `off` to its left."""
    ways = [((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b)) for a, b in itertools.pairwise(path)]
    out = []
    for i, (x, y) in enumerate(path):
        (a, b), (c, e) = ways[max(0, i - 1)], ways[min(i, len(ways) - 1)]
        fit = 1 + a * c + b * e
        out.append([x - (b + e) / fit * off, y + (a + c) / fit * off])
    return out


def pins(r: Recipe, x: float, y: float, z: float, columns: int, rows: int, high: float = 8.5, pitch: float = 2.54) -> None:
    """A pin header: one notched block for each column, as they snap apart."""
    r.box("plastic", (pitch * .98, rows * pitch, 2.5), (0, 0, 1.25), .4, [at(x + (i - (columns - 1) / 2) * pitch, y, z) for i in range(columns)])
    r.box("gold", (.64, .64, high), (0, 0, high / 2), .12, [at(x + (i - (columns - 1) / 2) * pitch, y + (j - (rows - 1) / 2) * pitch, z) for i in range(columns) for j in range(rows)])


def port(r: Recipe, mat: str, face: str, c: Any, w: float, h: float, depth: float, wall: float = .4, corner: float = .6,
         tongue: Any = None, floors: int = 1) -> None:
    """An open socket in a thin shell, seen from `face`; `c` is the middle of its mouth. Really hollow."""
    room = (h - wall) / floors - wall
    levels = [(i - (floors - 1) / 2) * (room + wall) for i in range(floors)]
    t = onto(face, *c)
    r.prism(mat, rounded(w, h, corner), -depth, 0, [rounded(w - 2 * wall, room, max(.05, corner - wall), 0, v, 3) for v in levels], .12, t=t)
    r.prism(mat, rounded(w, h, corner), -depth - .6, -depth, k=0, t=t)
    r.prism("glass", rounded(w - 2 * wall, h - 2 * wall, .1), -depth, -depth + .05, k=0, t=t)
    if tongue:
        name, a, b, lift = tongue
        for v in levels:
            r.box(name, (a, b, depth * .8), (0, v + lift, -depth * .55), .1, t)
            r.box("gold", (a * .1, .12, depth * .6), k=0, t=[onto(face, *(p + q for p, q in zip(c, turned(face, (i - 1.5) * a * .24, v + lift - b / 2 - .05, -depth * .5), strict=True))) for i in range(4)])


def turned(face: str, x: float, y: float, z: float) -> list[float]:
    m = onto(face)
    return [m[i * 4] * x + m[i * 4 + 1] * y + m[i * 4 + 2] * z for i in range(3)]


def terminals(r: Recipe, n: int, x: float, y: float, z: float, side: int, depth: float, high: float, pitch: float = 5) -> None:
    """A row of screw terminals whose wire holes look along `side` y."""
    long, front, back, sill = n * pitch, side * depth / 2, -side * depth / 2, high * .6
    behind = front - side * 2.6
    shape = [[front, sill], [behind, sill], [behind, 0], [back, 0], [back, high * .9], [back + side, high], [front - side * 1.6, high], [front, high * .84]]
    r.prism("terminal", shape, -long / 2, long / 2, k=.12, t=[0, 0, 1, x, 1, 0, 0, y, 0, 1, 0, z])
    spots = [(i - (n - 1) / 2) * pitch for i in range(n)]
    mouth = onto("y" if side > 0 else "-y", x, y + front, z + sill / 2)
    r.prism("terminal", rounded(long, sill, .05), -2.6, 0, [rounded(pitch * .66, sill * .66, .3, v, 0, 2) for v in spots], .12, t=mouth)
    r.box("zinc", (pitch * .6, .8, sill * .34), k=.1, t=[at(x + v, y + front - side * 1.9, z + sill * .34) for v in spots])
    tops = [at(x + v, y - side * .25, z + high, turn=.5 + i * .9) for i, v in enumerate(spots)]
    r.lathe("glass", [(0, 0), (1.95, 0), (1.95, .03), (0, .03)], tops)
    r.lathe("zinc", [(0, .03), (1.6, .03), (1.6, .1), (1.45, .2), (0, .2)], tops)
    r.box("glass", (2.9, .5, .02), (0, 0, .21), 0, tops)
    r.ink("glass", [[[x + (i - n / 2) * pitch, y + a] for a in (-depth * .3, depth * .3)] for i in range(1, n)], .22, at(z=z + high + .01))


def capacitor(r: Recipe, radius: float, high: float, places: list[tuple[float, float, float]]) -> None:
    """Standing electrolytic capacitors: a printed sleeve, a crimp, and a scored metal top."""
    k, spots = radius * .14, [at(x, y, z) for x, y, z in places]
    r.lathe("sleeve", [(0, 0), (radius * .9, 0), (radius, k), (radius, high * .1), (radius * .94, high * .13), (radius, high * .17), (radius, high - k), (radius * .9, high), (radius * .8, high), (0, high - .1)], spots)
    r.lathe("alu", [(0, high - .1), (radius * .79, high - .1), (radius * .79, high - .02), (0, high - .02)], spots)
    r.ink("shade", [[[-radius * .6, 0], [radius * .6, 0]], [[0, -radius * .6], [0, radius * .6]]], radius * .06, [at(x, y, z + high, turn=.6) for x, y, z in places])
    for x, y, z in places:
        side = beside_shaft(-.9, z + high * .56, x, y)
        r.ink("label", [[[-high * .38, 0], [high * .4, 0]]], radius * .62, side, bend=radius + .02)
        r.text("sleeve", "- - -", radius * .42, side, wide=high * .6, bend=radius + .04)


def beside_shaft(angle: float, z: float, x: float = 0, y: float = 0, level: bool = False) -> Move:
    """A place on the side of an upright shaft. Lines run up it, or round it when `level`."""
    c, s = math.cos(angle), math.sin(angle)
    return [-s, 0, c, x, c, 0, s, y, 0, 1, 0, z] if level else [0, s, c, x, 0, -c, s, y, 1, 0, 0, z]


@draws("controller_board")
def _(r: Recipe) -> None:
    name = str(r.part.parameters["board"])
    spec = CONTROLLER_BOARDS[name]
    w, d, t = (v * 1000 for v in spec["size"])
    top, hole, pi = t / 2, spec["hole_d"] * 500, "pi" in name
    spots = [(x * 1000 - w / 2, y * 1000 - d / 2) for x, y in spec["holes"]]
    mask = "pcb" if pi else "bluepcb"
    r.prism(mask, rounded(w, d, 3), -t / 2, top, [[x, y, hole] for x, y in spots], .08)
    r.tube("gold", hole * 1.9, hole, -t / 2 - .03, top + .03, .01, [at(x, y) for x, y in spots])
    if pi:
        pins(r, -w / 2 + 32.5, d / 2 - 3.5, top, 20, 2)
        r.box("tin", (15, 15, .8), (-w / 2 + 29, -1, top + .5), .1)
        r.box("tin", (13.4, 13.4, 1.5), (-w / 2 + 29, -1, top + 1.5), .5)
        r.text("etch", "CPU", 2.4, at(-w / 2 + 29, -1, top + 2.28))
        for size, x, y, word in (((11, 11, 1), 46, 6, "RAM"), ((7, 7, .9), 58, 2, "USB")):
            r.chip(size, (-w / 2 + x, y, top + size[2] / 2 + .1), 12, word, True)
        for y in (d / 2 - 9, d / 2 - 27):
            port(r, "tin", "x", (w / 2 + 2.3, y, top + 7.8), 14.5, 15.6, 15, .5, .7, ("blue", 11, 1.8, 1), 2)
        port(r, "tin", "x", (w / 2 + 2.2, -d / 2 + 10.25, top + 6.75), 16, 13.5, 18, 1.4, .5)
        for i, lamp in enumerate(("#E0B030", "#58C060")):
            r.box((lamp, 0, .3, 0), (.2, 2.4, 1.5), (w / 2 + 2.25, -d / 2 + 5 + i * 10.5, top + 1.5), 0)
        for x in (26, 39.5):
            port(r, "tin", "-y", (-w / 2 + x, -d / 2 - .8, top + 1.7), 7.2, 3.2, 6.6, .3, .7, ("plastic", 5, .7, 0))
        port(r, "tin", "-y", (-w / 2 + 11.2, -d / 2 - .8, top + 1.7), 9, 3.2, 6.8, .3, 1.5, ("plastic", 6.6, .7, 0))
        for x in (3, 45.5):
            y = 0 if x == 3 else -d / 2 + 13
            r.box("plastic", (2.4, 22, 4), (-w / 2 + x, y, top + 2), .2)
            r.box("white", (3, 22.6, 1.4), (-w / 2 + x, y, top + 4.7), .2)
    else:
        port(r, "tin", "-x", (-w / 2 - 6, d / 2 - 15, top + 5.4), 12, 10.8, 15.5, .6, .8, ("white", 6, 5, 0))
        r.box("plastic", (14, 9, 11), (-w / 2 + 5, -d / 2 + 7.5, top + 5.5), .4)
        r.lathe("glass", [(0, 0), (3, 0), (0, .03)], onto("-x", -w / 2 - 2, -d / 2 + 7.5, top + 6))
        r.lathe("bright", [(0, 0), (1, 0), (1, .1), (0, .1)], onto("-x", -w / 2 - 2, -d / 2 + 7.5, top + 6))
        mega = w > 90
        r.chip((14, 14, 1.4) if mega else (35, 7, 3.6), (8 if mega else 9, -4, top + (.9 if mega else 2.4)), 16 if mega else 14, "MCU", mega)
        for y, x, n in ((d / 2 - 2.5, 4, int((w - 30) / 2.54)), (-d / 2 + 2.5, 10, int((w - 42) / 2.54))):
            holes = [rounded(1.1, 1.1, .1, (i - (n - 1) / 2) * 2.54, 0, 1) for i in range(n)]
            r.prism("plastic", rounded(n * 2.54, 2.5, .1), top + 1, top + 8.5, holes, .12, t=at(x, y))
            r.box("plastic", (n * 2.54, 2.5, 1), (x, y, top + .5), 0)
        for y in (12, 19):
            capacitor(r, 3.2, 5.6, [(-w / 2 + 16, -d / 2 + y, top)])
    populate(r, w, d, top, name, mask)


def flat_board(r: Recipe, mat: str, word: str) -> None:
    size, c = r.solid(0)
    (cw, cd, ch), (cx, cy, cz) = r.solid(1)
    top = board(r, size, c, mat)
    high = cz + ch / 2 - top
    big = min(14, cw * .3, cd * .42)
    r.chip((big, big, 1.4), (cx - cw * .14, cy, top + .85), 14, word, True)
    # The tallest things reach the published height.
    can = min(high, 14)
    capacitor(r, cw * .075, can, [(cx + cw * .34, cy + s * cd * .2, top) for s in (-1, 1)])
    n = max(2, int(cw * .4 / 5))
    for s in (-1, 1):
        y = c[1] + s * (size[1] / 2 - 4.6)
        terminals(r, n, cx, y, top, s, 7.6, min(9, high))
        r.text("silk", "CAN 1" if s < 0 else "CAN 2", 1.5, at(cx - n * 2.5 - 4.4, y, top + .03), wide=7)
    if size[0] > 50:
        port(r, "tin", "-x", (c[0] - size[0] / 2 - .6, cy, top + 1.7), 9, 3.2, 6.8, .3, 1.5, ("plastic", 6.6, .7, 0))
        r.text("silk", "USB", 1.5, at(c[0] - size[0] / 2 + 3.6, cy + 6.4, top + .03))
    populate(r, size[0], size[1], top, r.part.name, mat, c[0], c[1])


@draws("bus_controller")
def _(r: Recipe) -> None:
    flat_board(r, "blackpcb", "MCU" if r.part.parameters.get("kind") == "mcu" else "CPU")


@draws("motor_driver")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    (cw, cd, ch), (cx, cy, cz) = r.solid(1)
    top = board(r, size, c, "blackpcb")
    high = cz + ch / 2
    fins = max(5, int(cw * .62 / 4))
    r.box("blackalu", (cw * .66, cd * .82, 3), (cx - cw * .14, cy, top + 4), .2)
    r.box("blackalu", (1.3, cd * .82, high - top - 5), (0, 0, (high + top + 5) / 2), .15, [at(cx - cw * .14 + (i - (fins - 1) / 2) * cw * .64 / (fins - 1), cy) for i in range(fins)])
    # The switches that the heat sink cools.
    r.box("chip", (5.6, 5, 2.3), k=.12, t=[at(cx - cw * .14 + (i - 1) * cw * .2, cy + s * cd * .26, top + 1.3) for i in range(3) for s in (-1, 1)])
    can = high - top
    capacitor(r, 4, can, [(cx + cw * .31, cy + y * cd * .3, top) for y in (-1, 1)])
    header(r, "x", (cx + cw * .5, cy, top + 3), cd * .34, 6, 6, 4)
    amps = r.part.parameters.get("continuous_current_a")
    if amps:
        r.text("silk", f"{figure(amps)} A", 2.2, at(cx - cw * .12, c[1] - size[1] / 2 + 3, top + .03), wide=size[0] * .3)
    populate(r, size[0], size[1], top, r.part.name, "blackpcb", c[0], c[1])


@draws("encoder")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    top = board(r, size, c, "blackpcb", 1.1, 2.4)
    r.chip((5, 5, 1.1), (0, 0, top + .7), 7)
    r.ink("silk", [circle(4.6, sides=32) + [[4.6, 0]]], .18, at(z=top + .03))
    high = r.solid(1)[1][2] + r.solid(1)[0][2] / 2
    header(r, "-y", (0, -size[1] / 2 + .8, (high + top) / 2), size[0] * .5, high - top, 3.6, 6)
    bits = r.part.parameters.get("bits")
    if bits:
        r.text("silk", f"{bits} BIT", 1.4, at(0, size[1] * .32, top + .03), wide=size[0] * .4)
    populate(r, size[0], size[1], top, r.part.name, "blackpcb", c[0], c[1])


def header(r: Recipe, face: str, c: Any, w: float, h: float, depth: float, count: int, mat: str = "nylon") -> None:
    """A small wire-to-board socket: an open shell with pins. `c` is the middle of its mouth."""
    t, wall = onto(face, *c), min(.7, h * .16)
    r.prism(mat, rounded(w, h, .2, steps=2), -depth, 0, [rounded(w - 2 * wall, h - 2 * wall, .1, steps=1)], .08, t=t)
    r.prism(mat, rounded(w, h, .2, steps=2), -depth - .4, -depth, k=0, t=t)
    r.box("glass", (w - 2 * wall, h - 2 * wall, .05), (0, 0, -depth + .03), 0, t)
    size = min(.5, w / count * .35)
    r.box("gold", (size, size, depth * .8), k=.05, t=[onto(face, *(p + q for p, q in zip(c, turned(face, (i - (count - 1) / 2) * (w - 2 * wall) / count, 0, -depth * .55), strict=True))) for i in range(count)])


@draws("imu_module")
def _(r: Recipe) -> None:
    (w, d, h), _p = r.solid(0)
    top = board(r, (w, d, 1.6), (0, 0, -h / 2 + .8), "blackpcb", 1.3, 2.6)
    r.chip((4, 4, 1), (0, d * .08, top + .6), 6, "IMU")
    r.box("plastic", (w * .7, 2.5, h / 2 - top), (0, -d / 2 + 1.6, (h / 2 + top) / 2), .15)
    r.box("gold", (.64, .64, h), (0, 0, 0), .1, [at((i - 2.5) * 2.54 * w * .7 / 15.3, -d / 2 + 1.6) for i in range(6)])
    # Which way the axes point, as printed on such boards.
    x, y, s = w * .24, d * .12, min(w, d) * .13
    r.ink("silk", [[[x, y + s], [x, y], [x + s, y]], [[x + s * .7, y + s * .25], [x + s, y], [x + s * .7, y - s * .25]], [[x - s * .25, y + s * .7], [x, y + s], [x + s * .25, y + s * .7]]], .16, at(z=top + .03))
    r.text("silk", "X", s * .6, at(x + s * 1.45, y, top + .03))
    r.text("silk", "Y", s * .6, at(x, y + s * 1.45, top + .03))
    populate(r, w, d, top, "imu", "blackpcb")


@draws("stepper_driver")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    top = board(r, size, c, "blackpcb", .5, 1)
    (cw, cd, ch), cc = r.solid(1)
    r.chip((cw * .6, cd * .6, 1), (cc[0], cc[1], top + .7), 7)
    # The black heat sink stuck on the chip.
    high = cc[2] + ch / 2
    r.box("blackalu", (cw, cd, 1), (cc[0], cc[1], top + 1.7), .15)
    r.box("blackalu", (cw, cd * .09, high - top - 1.5), (cc[0], cc[1], (high + top + 1.5) / 2), .1, [at(0, (i - 2.5) * cd * .182) for i in range(6)])
    r.lathe("tin", [(0, 0), (1.6, 0), (1.6, 1.5), (0, 1.5)], at(size[0] * .36, 0, top))
    r.box("glass", (2.2, .4, .02), (0, 0, 0), 0, [at(size[0] * .36, 0, top + 1.52, turn=a) for a in (.4, .4 + math.pi / 2)])
    (hw, hd, hh), hc = r.solid(2)
    low = hc[2] - hh / 2
    r.box("alu", (hw, hd, hh * .35), (hc[0], hc[1], hc[2] + hh * .32), .1)
    r.box("alu", (hw, 1, hh * .8), (hc[0], 0, low + hh * .4), .1, [at(0, hc[1] + (i - 2) * hd * .22) for i in range(5)])
    r.box("gold", (.6, .6, 9), (0, 0, -3), .1, [at((i - 3.5) * size[0] / 8.4, s * (size[1] / 2 - 1.2)) for i in range(8) for s in (-1, 1)])
    r.box("plastic", (size[0] * .97, 2.2, 2.4), (0, 0, -2), .1, [at(0, s * (size[1] / 2 - 1.2)) for s in (-1, 1)])
    r.ink("tin", [disc((i - 3.5) * size[0] / 8.4, s * (size[1] / 2 - 1.2), .62) for i in range(8) for s in (-1, 1)], .34, at(z=top + .03))
    populate(r, size[0], size[1], top, "stepper driver", "blackpcb", c[0], c[1])


def case(r: Recipe, mat: Any, size: Any, c: Any, seam: bool = True, k: float | None = None) -> None:
    w, d, h = size
    k = min(2.2, min(w, d) * .06, h * .18) if k is None else k
    x, y, z = c
    split = h * .12 if seam else h / 2
    if seam:
        # Two halves that meet in a fine shadow line.
        r.prism(mat, rounded(w, d, k * 2, x, y), z - h / 2, z + split - .1, k=.12, low=k * .7)
        r.prism(mat, rounded(w, d, k * 2, x, y), z + split + .1, z + h / 2, k=k * .7, low=.12)
        r.prism("glass", rounded(w - .8, d - .8, k * 2, x, y), z + split - .3, z + split + .3, k=0)
    else:
        r.prism(mat, rounded(w, d, k * 2, x, y), z - h / 2, z + h / 2, k=k)


def connectors(r: Recipe, w: float, d: float, z: float, count: int, side: int = 1, wide: float = 7) -> None:
    for i in range(count):
        y = (i - (count - 1) / 2) * min(wide * 1.35, d * .9 / count)
        size = min(wide, d * .8 / count)
        header(r, "x" if side > 0 else "-x", (side * (w / 2 + .5), y, z), size, 4.4, 3, 5)


@draws("flight_controller")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    w, d, h = size
    case(r, "blackalu", size, c)
    # A printed top plate: which way is forward, and the one blue stripe.
    lift, s = h / 2 + .02, min(w, d)
    r.prism("plastic", rounded(w * .66, d * .6, 1.5), h / 2 - .2, h / 2 + .01, k=0)
    r.text("silk", "FLIGHT", s * .13, at(-w * .06, d * .1, lift), wide=w * .4)
    r.text("silk", "CONTROLLER", s * .13, at(-w * .06, -d * .1, lift), wide=w * .4)
    r.ink("silk", [[[w * .2, -d * .13], [w * .28, 0], [w * .2, d * .13]]], s * .035, at(z=lift))
    r.box("blue", (w * .02, d * .6, .06), (-w * .32, 0, lift), 0)
    connectors(r, w, d, -h * .12, 4, 1, 8)
    connectors(r, w, d, -h * .12, 4, -1, 8)
    r.ball(("#52D67A", 0, .3, 0), (w * .4, d * .3, h / 2), .7)
    r.screws(2, [(x * (w / 2 - 4), y * (d / 2 - 4)) for x in (-1, 1) for y in (-1, 1)], h / 2 - 1.2)


@draws("gnss_module")
def _(r: Recipe) -> None:
    (w, d, h), _p = r.solid(0)
    R = min(w, d) / 2
    if abs(w - d) < 1:
        r.lathe("plastic", [(0, -h / 2), (R - 1, -h / 2), (R, -h / 2 + 1), (R, -h * .12), (R - .5, -h * .1), (0, -h * .1)])
        dome = [(R * math.sin(a), -h * .08 + h * .58 * math.cos(a) ** .55) for a in (k / 18 * math.pi / 2 for k in range(18))]
        r.lathe("white", [(0, -h * .08), (R, -h * .08), *reversed(dome)], soft=True)
        r.lathe("glass", [(0, 0), (1.1, 0), (0, .02)], [at(x * R * .66, y * R * .66, -h / 2 - .01, "-z") for x in (-1, 1) for y in (-1, 1)])
    else:
        case(r, "white", (w, d, h), (0, 0, 0))
    z = h / 2 + .03
    r.text("sleeve", "GNSS", R * .2, at(0, -R * .12, z))
    r.ink("sleeve", [[[-R * .13, R * .16], [0, R * .32], [R * .13, R * .16]]], R * .035, at(z=z))
    r.lathe("wireblack", [(0, 0), (2.8, 0), (2.8, 2), (2.2, 4), (0, 4)], at(-R + .6, 0, -h * .28, "x", 0)[:3] + [-R - 3] + at(0, 0, -h * .28, "x")[4:])
    r.wire("wireblack", [(-R - 14 * u, 0, -h * .28 - 2 * u * u) for u in (k / 6 for k in range(7))], 1.7)


@draws("radio_receiver")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    w, d, h = size
    case(r, "plastic", size, c)
    r.box("label", (w * .6, d * .55, .06), (0, 0, h / 2 + .01), 0)
    z = h / 2 + .06
    r.box("sleeve", (w * .6, d * .15, .02), (0, d * .2, z - .02), 0)
    r.text("silk", "RADIO", d * .085, at(0, d * .2, z), wide=w * .5)
    r.text("sleeve", "RECEIVER", d * .095, at(0, d * .02, z), wide=w * .5)
    r.ink("sleeve", [[[(q - 14) * w * .019, -d * .2], [(q - 14) * w * .019, -d * .1]] for q in range(29) if q % 3 != 1 or q % 7 == 0], w * .007, at(z=z))
    pins(r, -w / 2 + 3, 0, -h / 2 + 1, 3, 6, 6)
    for s in (-1, 1):
        r.wire("wireblack", [(w / 2 - 1 + 26 * u, s * (d * .3 + 14 * u * u), 0) for u in (k / 8 for k in range(9))], .6)
        r.wire("bright", [(w / 2 + 25, s * (d * .3 + 14), 0), (w / 2 + 38, s * (d * .3 + 24), 0)], .35)


@draws("power_module")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    w, d, h = size
    case(r, "sleeve", size, c, False)
    z = h / 2 + .06
    r.box("label", (w * .62, d * .56, .06), (0, 0, h / 2 + .01), 0)
    r.text("sleeve", "POWER MODULE", d * .1, at(0, d * .13, z), wide=w * .54)
    r.box("blue", (w * .62, d * .04, .02), (0, 0, z - .02), 0)
    r.text("sleeve", "IN", d * .09, at(-w * .2, -d * .14, z))
    r.text("sleeve", "OUT", d * .09, at(w * .19, -d * .14, z))
    r.ink("sleeve", [[[-w * .09, -d * .14], [w * .06, -d * .14]], [[w * .035, -d * .17], [w * .065, -d * .14], [w * .035, -d * .11]]], d * .018, at(z=z))
    r.leads(["red", "wireblack"], 1.7, (w / 2 - .5, 0, 0), 6, 18, 1)
    r.leads(["red", "wireblack"], 1.7, (-w / 2 + .5, 0, 0), 6, 18, -1)


def xt(r: Recipe, x0: float, x1: float, d: float, h: float, tip: float, name: str = "", z: float = 0) -> None:
    """A two-pole XT power plug from x0 to x1 that opens towards +x: a keyed shell round two gold pins."""
    long = x1 - x0
    mouth, cut, wall = x1 - long * .42, h * .3, h * .13
    shell = [[-d / 2, -h / 2], [d / 2 - cut, -h / 2], [d / 2, -h / 2 + cut], [d / 2, h / 2 - cut], [d / 2 - cut, h / 2], [-d / 2, h / 2]]
    inner = [[y * (1 - 2 * wall / d), v * (1 - 2 * wall / h)] for y, v in shell]
    along = [0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, z]
    r.prism("yellow", shell, mouth, x1, [inner], .25, t=along)
    r.prism("yellow", [[y * .93, v * .93] for y, v in shell], x0 + long * .1, mouth + .3, k=.2, t=along)
    r.prism("yellow", shell, x0, x0 + long * .2, k=.3, t=along)
    # Grip ribs on both narrow sides.
    r.box("yellow", (long * .035, d * .98, h * .46), k=.1, t=[at(x0 + long * (.27 + i * .075), 0, z) for i in range(4)])
    pole = [at(0, s * d * .235, z, "x") for s in (-1, 1)]
    r.lathe("gold", [(0, mouth - 1), (h * .2, mouth - 1), (h * .2, tip - h * .1), (h * .13, tip), (0, tip)], pole)
    r.tube("gold", h * .23, h * .17, x0 - long * .14, x0 + 1, .1, pole)
    r.text("mould", "+", h * .3, onto("x", mouth + .32, -d * .38, z + h * .22))
    if name:
        r.text("mould", name, h * .34, at((x0 + mouth) / 2 + long * .06, 0, z + h * .465 + .03), wide=long * .34)


@draws("battery_pack")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    w, d, h = size
    known = r.part.parameters
    case(r, "film", size, c, False, min(3, d * .08))
    # The label: only what the catalogue knows of this pack.
    z, lw, ld, lx = h / 2 + .06, w * .74, d * .7, -w * .04
    r.box("sleeve", (lw, ld, .06), (lx, 0, h / 2 + .01), 0)
    r.box("blue", (lw * .03, ld, .02), (lx - lw * .485, 0, z - .02), 0)
    cells, amps, volts, watts, rate = (known.get(k) for k in ("series_cells", "capacity_ah", "nominal_voltage_v", "nominal_energy_wh", "discharge_rate_c"))
    if amps:
        r.text("silk", f"{figure(amps * 1000)} MAH", ld * .24, at(lx - lw * .13, ld * .2, z), wide=lw * .54)
    facts = [f"{figure(volts)} V" if volts else "", f"{figure(watts)} WH" if watts else "", f"{figure(rate)}C" if rate else ""]
    r.text("silk", "  ".join(f for f in facts if f), ld * .12, at(lx - lw * .13, -ld * .1, z), wide=lw * .54)
    if cells:
        r.text("silk", f"{cells}S", ld * .4, at(lx + lw * .345, 0, z), wide=lw * .17)
    r.text("silk", "LITHIUM  RECHARGE WITH CARE", ld * .07, at(lx - lw * .13, -ld * .32, z), wide=lw * .54)
    r.ink("silk", [[[lx + lw * .2, -ld * .4], [lx + lw * .2, ld * .4]]], .25, at(z=z))
    # The tape round the middle and the foil's end folds.
    r.box("plastic", (w * .05, d + .16, h + .16), (w * .42, 0, 0), min(3, d * .08) * .9)
    (wr, _i, wl), (wx, y, wz) = r.solid(2)
    end = wx + wl / 2
    r.leads(["wireblack", "red"] if y > 0 else ["red", "wireblack"], wr * 1.5, (w / 2 - 1, 0, wz), min(8, abs(y) * 2), end - w / 2 - 6, 1)
    xt(r, end - 9, end + 4, 15.5, 7.8, end + 3, "", wz)
    # The balance lead: one thin wire for each cell and one more.
    n = int(cells or 3) + 1
    side = d * .28
    for i in range(n):
        off = (i - (n - 1) / 2) * 1.3
        r.wire("wireblack" if i == 0 else "red" if i == n - 1 else "white", [(w / 2 - 1 + 15 * u, side + off * (1 + .9 * u), h * .22 - (h * .3) * u * u) for u in (k / 8 for k in range(9))], .5)
    header(r, "x", (w / 2 + 19, side, -h * .08), n * 2.5 + 1, 4.4, 4, n)


@draws("battery_cell")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    (n, _j, nh), (_x, _y, nz) = r.solid(1)
    cell(r, R, h, n, nz + nh / 2)


def cell(r: Recipe, R: float, h: float, nub: float, top: float) -> None:
    H = h / 2
    r.lathe("wrap", [(R * .82, -H + .15), (R - .7, -H + .1), (R, -H + .8), (R, H - .9), (R - .5, H - .25), (R * .82, H - .2)], soft=True)
    r.rod("bright", R * .84, -H, -H + .5, .15)
    r.tube("white", R * .83, nub * 1.25, H - .6, H - .15, .05)
    r.lathe("bright", [(0, H - .6), (nub * 1.25, H - .6), (nub * 1.1, H - .2), (nub, top - .3), (nub * .9, top), (0, top)])
    # Printed along the sleeve: the size, and what else the part states.
    known = r.part.parameters
    volts, amps = known.get("nominal_voltage_v"), known.get("capacity_ah")
    size = next((w for w in str(known.get("designation", "")).replace("_", " ").split() if w.isdigit() and len(w) == 5), "")
    facts = "  ".join(f for f in ("LI-ION", f"{figure(volts)} V" if volts else "", f"{figure(amps * 1000)} MAH" if amps else "") if f)
    for angle in (-.75, -.75 + math.pi):
        r.text("silk", size or "CELL", R * .55, beside_shaft(angle - .3, 0), wide=h * .5, bend=R + .03)
        r.text("silk", facts, R * .24, beside_shaft(angle + .34, 0), wide=h * .7, bend=R + .03)
        r.text("silk", "+", R * .6, beside_shaft(angle, H * .78), bend=R + .03)
        r.text("silk", "-", R * .6, beside_shaft(angle, -H * .78), bend=R + .03)


@draws("cell")
def _(r: Recipe) -> None:
    s = r.part.solids[0]
    if s.shape != "cylinder":
        raise KeyError("pouch")
    R, h = s.radius_m * 1000, s.height_m * 1000
    cell(r, R, h - 1, R * .4, h / 2)


@draws("electronic_speed_controller")
def _(r: Recipe) -> None:
    size, c = r.solid(0)
    w, d, h = size
    case(r, "sleeve", size, c, False)
    (fw, fd, fh), (_x, _y, fz) = r.solid(1)
    n = max(6, int(fd / 3.6))
    r.box("blackalu", (fw, fd, 1), (0, 0, h / 2 + .3), .2)
    r.box("blackalu", (fw, 1.1, fz + fh / 2 - h / 2 + .6), (0, 0, (fz + fh / 2 + h / 2) / 2), .15, [at(0, (i - (n - 1) / 2) * (fd - 1.2) / (n - 1)) for i in range(n)])
    room = (w - fw) / 2
    if room > 3:
        r.text("silk", "ESC", room * .5, at(-w / 2 + room * .54, 0, h / 2 + .03, turn=math.pi / 2), wide=d * .6)
    r.text("silk", str(r.part.parameters.get("designation", "")), h * .34, onto("-y", 0, -d / 2 - .03, 0), wide=w * .8)
    p, q = r.solid(2), r.solid(4)
    r.leads(["red", "wireblack"], p[0][0] * 1.3, (-w / 2 + 1, 0, 0), abs(p[1][1]) * 2, abs(p[1][0]) + p[0][2] / 2 - w / 2, -1)
    r.leads(["yellow", "wireblack", "red"], q[0][0] * 1.3, (w / 2 - 1, 0, 0), abs(q[1][1]), q[1][0] + q[0][2] / 2 - w / 2, 1)


@draws("power_supply")
def _(r: Recipe) -> None:
    low, high = bounds(r.part)
    w, d, h = (b - a for a, b in zip(low, high, strict=True))
    tail = 16
    # A perforated steel cover over a tray that leaves the terminals open.
    cover = w - tail
    nx, ny = int(cover * .8 / 9), int(d * .7 / 9)
    holes = [[-tail / 2 + (i - (nx - 1) / 2) * 9 + (4.5 if j % 2 else 0) - 2, (j - (ny - 1) / 2) * 8, 2.4] for i in range(nx) for j in range(ny)] if nx * ny < 160 else []
    r.prism("sheet", rounded(cover, d, 1, -tail / 2), h / 2 - 1, h / 2, holes, 0)
    r.box("sheet", (w, d, 1), (0, 0, -h / 2 + .5), .1)
    for s in (-1, 1):
        r.box("sheet", (cover, 1, h - 2), (-tail / 2, s * (d / 2 - .5), 0), .1)
    r.box("sheet", (1, d - 2, h - 2), (-w / 2 + .5, 0, 0), .1)
    # The rating label on the side.
    side = onto("-y", -tail / 2 - cover * .08, -d / 2 - .02, 0)
    lw, lh, known = cover * .7, h * .66, r.part.parameters
    r.box("label", (lw, lh, .06), (0, 0, 0), 0, side)
    side = onto("-y", -tail / 2 - cover * .08, -d / 2 - .06, 0)
    volts, watts = known.get("voltage_v"), known.get("watts")
    r.text("sleeve", "SWITCHING POWER SUPPLY", lh * .13, moved(side, -lw * .1, lh * .32), wide=lw * .7)
    if volts and watts:
        r.text("sleeve", f"{figure(volts)} V DC   {figure(watts)} W", lh * .22, moved(side, -lw * .1, 0), wide=lw * .7)
        r.text("sleeve", f"OUTPUT {figure(watts / volts)} A MAX", lh * .11, moved(side, -lw * .1, -lh * .3), wide=lw * .7)
    x, s = lw * .38, lh * .3
    r.ink("sleeve", [[[x - s, -s * .8], [x, s], [x + s, -s * .8], [x - s, -s * .8]], [[x + s * .12, s * .45], [x - s * .2, -s * .1], [x + s * .2, -s * .1], [x - s * .08, -s * .6]]], s * .11, side)
    r.box("pcb", (w - 4, d - 4, 1.6), (0, 0, -h / 2 + 4), 0)
    r.box("yellow", (w * .17, d * .32, h * .7), (-w * .1, 0, -h * .08), 1)
    r.box("copper", (w * .13, d * .36, h * .4), (-w * .1, 0, -h * .08), 2)
    r.rod("film", h * .24, -h / 2 + 5, h / 2 - 4, .8, [at(w * .14, y * d * .28) for y in (-1, 0, 1)])
    r.box("blackalu", (w * .3, 3, h * .7), (-w * .25, d * .36, -h * .05), .3)
    count = max(5, min(9, int(d / 11)))
    step = (d - 14) / count
    r.box("plastic", (tail - 2, d - 10, h * .34), (w / 2 - tail / 2, 0, -h / 2 + 4 + h * .17), .4)
    spots = [at(w / 2 - tail / 2, (i - (count - 1) / 2) * step, -h / 2 + 4 + h * .34) for i in range(count)]
    r.box("plastic", (tail - 2, 1.2, 5), (0, step / 2, 2), .1, spots)
    r.box("brass", (tail - 5, step * .66, .8), (0, 0, .4), .1, spots)
    r.lathe("zinc", [(0, .8), (3.1, .8), (3.1, 2.4), (2.5, 3), (0, 3)], spots, True)
    cross = [at(*(m[k] for k in (3, 7)), m[11] + 3.02, turn=.4 + i * 1.1 + a) for i, m in enumerate(spots) for a in (0, math.pi / 2)]
    r.box("glass", (3.6, .7, .02), k=0, t=cross)
    # What each screw is for, on the strip below them.
    names = ["L", "N", "G", *["-V"] * ((count - 2) // 2), *["+V"] * ((count - 3) // 2)]
    for i, word in enumerate(names[:count]):
        r.text("silk", word, min(3.2, h * .1), onto("x", w / 2 - .97, (i - (count - 1) / 2) * step, -h / 2 + 4 + h * .16), wide=step * .7)


@draws("camera_module")
def _(r: Recipe) -> None:
    (w, d, h), _p = r.solid(0)
    top, R = h / 2, min(w, d) * .33
    base = h * .1
    floor = board(r, (w, d, 1.6), (0, 0, -h / 2 + .8), "blackpcb", 1.1, 2.3)
    r.box("plastic", (w * .68, d * .68, base + h / 2 - 1.6), (0, 0, (base - h / 2 + 1.6) / 2), .8)
    n = 40
    grip = [[x * math.cos(a / n * TAU), x * math.sin(a / n * TAU)] for a, x in ((0, R), (.5, R), (.6, R * .96), (.9, R * .96))]
    r.prism("blackalu", grip, base + .5, top - 1.4, [[0, 0, R * .8]], .1, n)
    r.lathe("blackalu", [(0, base - .1), (R * .92, base - .1), (R * .92, base + .6), (0, base + .6)])
    r.lathe("blackalu", [(R * .56, top - 3), (R * .84, top - 1.5), (R * .84, top), (R * .97, top), (R * .97, top - 1.5), (R * .8, top - 3.2)])
    r.ball("lens", (0, 0, top - 3.4), [R * .62, R * .62, 2.2])
    r.tube("rubber", R * .8, R * .56, top - 3.6, top - 3)
    r.tube("silk", R * .92, R * .9, top - .01, top + .02, 0)
    populate(r, w, d, floor, "camera", "blackpcb")


@draws("lidar_module")
def _(r: Recipe) -> None:
    R, h = r.mm("diameter_m") / 2, r.mm("height_m")
    H = h / 2
    # A finned foot, a smoked window the laser looks through, and a metal cap.
    n = 48
    fin = [[x * math.cos(a / n * TAU), x * math.sin(a / n * TAU)] for a, x in ((0, R), (.55, R), (.62, R - 1.3), (.93, R - 1.3))]
    r.lathe("blackalu", [(0, -H), (R - 1, -H), (R, -H + 1), (R, -H * .78), (0, -H * .78)])
    r.prism("blackalu", fin, -H * .78, -H * .4, k=0, n=n)
    r.lathe("blackalu", [(0, -H * .4), (R, -H * .4), (R, -H * .3), (R - .8, -H * .25), (0, -H * .25)])
    r.lathe("window", [(0, -H * .25), (R * .95, -H * .25), (R * .965, 0), (R * .95, H * .5), (0, H * .5)], soft=True)
    r.lathe("blackalu", [(0, H * .5), (R - .8, H * .5), (R, H * .55), (R, H - 2.2), (R - 2.2, H), (0, H)])
    r.lathe("blue", [(R - .3, H * .58), (R + .02, H * .58), (R + .02, H * .64), (R - .3, H * .64)])
    r.text("silk", "LIDAR", R * .2, at(0, -R * .1, H + .03))
    r.ink("silk", [[[-R * .12, R * .62], [0, R * .76], [R * .12, R * .62]]], R * .035, at(z=H + .03))
    r.text("silk", "0", R * .13, at(0, R * .42, H + .03))
    r.lathe("glass", [(0, 0), (1.7, 0), (0, .02)], ring(4, R * .72, H + .01, math.pi / 4))
    r.screws(1.8, [(R * .72 * math.cos(a), R * .72 * math.sin(a)) for a in (math.pi / 4 + k * math.pi / 2 for k in range(4))], H - 1.5)
    r.rod("steel", 4, 0, 9, .5, at(-R - 6, 0, -H * .62, "x"))
    r.rod("wireblack", 2.4, 0, 12, .5, at(-R - 17, 0, -H * .62, "x"))


@draws("connector")
def _(r: Recipe) -> None:
    (w, d, h), _p = r.solid(0)
    (cw, _d, _h), (cx, _y, _z) = r.solid(1)
    n = max(1, int(r.part.parameters.get("circuits", 2)))
    name = str(r.part.parameters.get("designation", ""))
    if "xt" in name.lower() and n == 2:
        return xt(r, -w / 2, w / 2, d, h, max(cx + cw / 2, w / 2 - .6), name.replace("_", " "))
    housing(r, w, d, h, n, "plastic")


def housing(r: Recipe, w: float, d: float, h: float, n: int, mat: str) -> None:
    """A wire housing that opens towards +x: real pockets, a latch, and crimped wires behind."""
    step = d * .92 / n
    along = [0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0]
    ys = [(i - (n - 1) / 2) * step for i in range(n)]
    outline = [[-d / 2, -h / 2], [d / 2, -h / 2], [d / 2, h * .36], [d / 2 - h * .14, h / 2], [-d / 2 + h * .14, h / 2], [-d / 2, h * .36]]
    r.prism(mat, outline, -w * .1, w / 2, [rounded(step * .68, h * .52, .15, y, -h * .04, 2) for y in ys], .25, t=along)
    r.prism(mat, outline, -w / 2, -w * .1, k=.12, low=.3, t=along)
    r.box("glass", (.05, d * .9, h * .6), (-w * .1 + .03, 0, 0), 0)
    r.box("gold", (w * .4, step * .3, h * .2), k=.08, t=[at(w * .16, y, -h * .04) for y in ys])
    # The latch: a springy arm with a thumb rest and a hook.
    arm = min(d * .42, 6)
    r.box(mat, (w * .62, arm, h * .09), (w * .02, 0, h * .6), .12)
    r.box(mat, (w * .1, arm, h * .16), (-w * .1, 0, h * .54), .1)
    r.box(mat, (w * .09, arm * 1.15, h * .1), (-w * .25, 0, h * .66), .12, [at(k * w * .05) for k in range(2)])
    r.box(mat, (w * .1, arm * .8, h * .1), (w * .27, 0, h * .68), .15)
    for i, y in enumerate(ys):
        r.wire(["red", "wireblack", "yellow", "white", "blue"][i % 5], [(-w / 2 + 1 - 14 * u, y * (1 + .25 * u * u), -2 * u * u) for u in (k / 10 for k in range(11))], min(1, step * .3))


@draws("electrical_connector")
def _(r: Recipe) -> None:
    (w, d, h), _p = r.solid(0)
    housing(r, w, d, h, int(r.part.parameters.get("pin_count", 2)), "nylon")


@draws("limit_switch")
def _(r: Recipe) -> None:
    (w, d, h), _p = r.solid(0)
    pitch = r.mm("hole_pitch_m") / 2
    face = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0]
    r.prism("plastic", rounded(w, h, .5), -d / 2, d / 2, [[s * pitch / 1, -h * .22, 1.1] for s in (-1, 1) if pitch + 1.2 < w / 2] or [[s * w * .32, -h * .2, 1] for s in (-1, 1)], .2, t=face)
    r.box("red", (1.6, 1.8, 1.2), (w * .16, 0, h / 2 + .3), .4)
    (lw, ld, lt), (lx, _y, lz) = r.solid(1)
    tilt = r.part.solids[1].transform.rotation_euler_xyz_rad[1]
    c, s = math.cos(tilt), math.sin(tilt)
    r.box("bright", (lw, ld, lt), t=[c, 0, s, lx, 0, 1, 0, 0, -s, 0, c, lz], k=.08)
    for i in range(2, len(r.part.solids)):
        size, place = r.solid(i)
        r.box("brass", size, place, .08)


@draws("hobby_servo")
def _(r: Recipe) -> None:
    (w, d, h), _p = r.solid(0)
    (lw, ld, lt), (_x, _y, lz) = r.solid(1)
    (cr, _i, ch), (cx, _y, cz) = r.solid(2)
    (s, _j, sh), (sx, _y, sz) = r.solid(3)
    k = min(1.2, d * .06)
    case(r, "plastic", (w, d, h), (0, 0, 0), k=k)
    ear = (lw - w) / 2
    y = d * .25
    r.box("sleeve", (w * .84, .1, h * .5), (0, -d / 2 - .02, -h * .14), 0)
    here = onto("-y", 0, -d / 2 - .09, -h * .14)
    r.box("blue", (w * .84, h * .035, .02), (0, h * .225, 0), 0, here)
    r.text("silk", "SERVO", h * .15, moved(here, 0, h * .06), wide=w * .7)
    r.text("silk", f"{r.part.parameters.get('frame', '')} SIZE", h * .075, moved(here, 0, -h * .12), wide=w * .7)
    r.prism("plastic", rounded(lw, ld, 1.2), lz - lt / 2, lz + lt / 2, [[a * (w / 2 + ear * .5), b * y, min(ear * .3, 2.2)] for a in (-1, 1) for b in (-1, 1)], .25)
    r.lathe("plastic", [(0, h / 2 - .1), (cr * 1.05, h / 2 - .1), (cr, cz + ch / 2 - .6), (cr - .6, cz + ch / 2), (0, cz + ch / 2)], at(cx))
    n = 25
    spline = [[x * math.cos(a / n * TAU), x * math.sin(a / n * TAU)] for a, x in ((0, s), (.5, s * .9))]
    r.prism("brass", spline, cz + ch / 2 - .1, sz + sh / 2, [[0, 0, s * .4]], .15, n, at(sx))
    r.screws(1.8, [(a * (w / 2 - 2.6), b * (d / 2 - 2.6)) for a in (-1, 1) for b in (-1, 1)], h / 2 - 1)
    for i, mat in enumerate((("#6B3E1E", 0, .45, 0), "red", "orange")):
        r.wire(mat, [(-w / 2 + 1 - 22 * u, (i - 1) * 1.3, -h * .3 - 5 * u * u) for u in (q / 8 for q in range(9))], .62)


@draws("rotary_encoder")
def _(r: Recipe) -> None:
    (R, _i, h), _p = r.solid(0)
    (s, _j, sh), (_x, _y, sz) = r.solid(1)
    H = h / 2
    r.lathe("blackalu", [(0, -H), (R - .8, -H), (R, -H + .8), (R, H - 1.6), (R - .4, H - 1.4), (R - .4, H - 1), (R, H - .8), (R - .4, H), (0, H)])
    r.tube("alu", s * 2.6, s, H - .1, H + 1.5)
    r.rod("bright", s, H, sz + sh / 2, s * .14)
    r.screws(2, [(R * .74 * math.cos(a), R * .74 * math.sin(a)) for a in (k / 3 * TAU for k in range(3))], H - 1)
    r.rod("wireblack", min(2.4, h * .2), 0, 16, .3, at(R - 1, 0, -H * .3, "x"))


@draws("force_torque_sensor")
def _(r: Recipe) -> None:
    R, H = r.mm("diameter_m") / 2, r.mm("height_m") / 2
    r.lathe("alu", [(0, -H), (R - .6, -H), (R, -H + .6), (R, -H * .5), (R * .94, -H * .46), (0, -H * .46)])
    r.rod("blackalu", R * .94, -H * .5, H * .5, .2)
    r.lathe("alu", [(0, H * .46), (R * .94, H * .46), (R, H * .5), (R, H - .6), (R - .6, H), (R * .4, H), (R * .4, H - 2), (0, H - 2)])
    d = max(2, R * .13)
    r.lathe("glass", [(0, 0), (d * .55, 0), (0, .02)], ring(4, R * .72, H + .01, math.pi / 4))
    r.screws(d * .6, [(R * .72 * math.cos(a), R * .72 * math.sin(a)) for a in (k * math.pi / 2 for k in range(4))], H - d * .35)
    r.rod("wireblack", 2, 0, 14, .3, at(R * .9, 0, 0, "x"))


@draws("wire")
def _(r: Recipe) -> None:
    (R, _i, l), _p = r.solid(0)
    n, H = int(r.part.parameters.get("conductors", 1)), l / 2
    strip = min(8, l * .04)
    colors = ["red", "wireblack", "yellow", "blue", "white", "orange"]
    if n <= 1:
        r.rod("red", R, -H + strip, H - strip, .1, at(along="x"))
        r.rod("copper", R * .62, -H, H, .1, at(along="x"))
        return
    small = R / (1 + 1 / math.sin(math.pi / n)) if n > 2 else R / 2
    turns = max(2, l / (R * 22))
    steps = min(900, int(turns * 16))
    for i in range(n):
        a0 = i / n * TAU
        path = [((k / steps * 2 - 1) * (H - strip), (R - small) * math.cos(a0 + k / steps * turns * TAU), (R - small) * math.sin(a0 + k / steps * turns * TAU)) for k in range(steps + 1)]
        r.wire(colors[i % 6], path, small)
        for end, s in ((path[0], -1), (path[-1], 1)):
            r.wire("copper", [end, (s * H, end[1], end[2])], small * .6)


# ------------------------------------------------------------------ flight
@draws("propeller")
def _(r: Recipe) -> None:
    (hub, _i, hh), _p = r.solid(0)
    (bore, _j, _h), _q = r.solid(1)
    boxes = [s for s in r.part.solids if s.shape == "box"]
    blades = int(r.part.parameters["blade_count"])
    each = len(boxes) // blades
    # An airfoil round each published station: chord, thickness and twist are the part's.
    foil = [(.5 * math.cos(a), .5 * math.sin(a) * (.35 + .65 * (.5 + .5 * math.cos(a)) ** .6)) for a in (k / 24 * TAU for k in range(24))]
    for b in range(blades):
        rows = []
        for s in boxes[b * each:(b + 1) * each]:
            m = s.transform.matrix
            _l, chord, thick = s.size_m
            rows.append([[float(sum(m[i][j] * v for j, v in enumerate((0, u * chord, w * thick * 1.15 + (.25 - u * u) * chord * .1))) + m[i][3]) * 1000 for i in range(3)] for u, w in foil])
        root = rows[0]
        mid = [sum(p[i] for p in root) / len(root) for i in range(3)]
        reach = math.hypot(mid[0], mid[1])
        rows.insert(0, [[mid[0] * hub * .55 / reach + (p[0] - mid[0]) * .7, mid[1] * hub * .55 / reach + (p[1] - mid[1]) * .7, p[2] * .85] for p in root])
        last = rows[-1]
        tip = [sum(p[i] for p in last) / len(last) for i in range(3)]
        past = r.part.solids[-1].radius_m * 1000
        step = [tip[0] / math.hypot(tip[0], tip[1]) * past * 2.6, tip[1] / math.hypot(tip[0], tip[1]) * past * 2.6]
        for u in (.4, .75, 1):
            q = math.sqrt(1.02 - u * u)
            rows.append([[tip[0] + step[0] * u + (p[0] - tip[0]) * q, tip[1] + step[1] * u + (p[1] - tip[1]) * q, tip[2] + (p[2] - tip[2]) * q] for p in last])
        r.add("skin", "carbon", g=rows)
    r.tube("carbon", hub, bore, -hh / 2, hh / 2, .6)
    r.tube("alu", bore * 1.9, bore, -hh / 2 - .2, hh / 2 + .3, .2)


# ------------------------------------------------------------------ everything else
@draws("multirotor_frame")
def _(r: Recipe) -> None:
    plain(r)


def surface(material: str, color: str) -> tuple[str, float, float, int]:
    """The finish of a named material, keeping the part's own color."""
    text = material.lower()
    for words, name in ((("carbon-fib", "carbon fib", "cfrp"), "carbon"), (("fr-4", "fr4"), "pcb"), (("rubber", "nbr", "silicone", "epdm", "tpu"), "rubber"),
                        (("petg", "pla", "printed"), "print"), (("plywood", "birch", "oak", "wood", "mdf"), "wood"), (("brass", "bronze"), "brass"),
                        (("copper",), "copper"), (("alumin", "6061", "6063", "7075"), "alu"), (("bearing steel", "chrome"), "bright"), (("stainless", "a2", "a4-"), "stainless"),
                        (("cast", "zinc"), "cast"), (("electrical steel",), "iron"), (("steel", "iron", "titanium"), "steel"), (("glass",), "glass")):
        if any(word in text for word in words):
            look = STUFF[name]
            dark = sum(int(color[i:i + 2], 16) for i in (1, 3, 5)) < 240
            if look[1]:  # Metals reflect their own color. A dark one is coated.
                return (color, .8, max(look[2], .36), look[3]) if dark else look
            return (color, *look[1:])
    return (color, 0, .46, 14)


def outline_of(solid: Any) -> list[list[float]]:
    if solid.shape == "box":
        w, d, _h = (v * 1000 for v in solid.size_m)
        return rounded(w, d, .01, steps=1)
    return circle(solid.radius_m * 1000, sides=72)


def plain(r: Recipe) -> None:
    """The part's own envelope solids, exact, with real edges and drilled holes."""
    cuts = [s for s in r.part.solids if s.operation == "cut"]
    for s in r.part.solids:
        if s.operation == "cut":
            continue
        mat, m = surface(s.material, s.color_hex), s.transform.matrix
        t = [float(m[i][j]) * (1000 if j == 3 else 1) for i in range(3) for j in range(4)]
        holes = drilled(s, cuts)
        if holes:
            h = (s.size_m[2] if s.shape == "box" else s.height_m) * 500
            if s.inner_radius_m:
                holes.append([0, 0, s.inner_radius_m * 1000])
            r.prism(mat, outline_of(s), -h, h, holes, t=t)
        elif s.shape == "box":
            r.box(mat, [v * 1000 for v in s.size_m], t=t)
        elif s.shape in {"cylinder", "tube"}:
            h = s.height_m * 500
            r.tube(mat, s.radius_m * 1000, (s.inner_radius_m or 0) * 1000, -h, h, t=t)
        elif s.shape == "cone":
            h, a, b = s.height_m * 500, s.radius_m * 1000, s.top_radius_m * 1000
            r.lathe(mat, [(0, -h), (a, -h), (b, h), (0, h)], t)
        elif s.shape == "sphere":
            r.ball(mat, (0, 0, 0), s.radius_m * 1000, t)
        else:
            raise KeyError(s.shape)


def drilled(body: Any, cuts: list[Any]) -> list[list[float]]:
    """Holes straight through a body, as circles in its own frame. Anything else is refused."""
    if not cuts:
        return []
    low, high = body.mesh().bounds()
    holes = []
    for cut in cuts:
        a, b = cut.mesh().bounds()
        if any(b[i] <= low[i] or a[i] >= high[i] for i in range(3)):
            continue
        m, n = body.transform.matrix, cut.transform.matrix
        gap = [float(n[i][3] - m[i][3]) for i in range(3)]
        x, y, z = (sum(float(m[i][k]) * gap[i] for i in range(3)) for k in range(3))
        if cut.shape == "cylinder" and body.shape in {"box", "cylinder", "tube"}:
            half = (body.size_m[2] if body.shape == "box" else body.height_m) / 2
            straight = abs(sum(float(m[i][2] * n[i][2]) for i in range(3))) > .9999
            reach = [abs(v) + cut.radius_m for v in (x, y)]
            inside = max(reach[0] - body.size_m[0] / 2, reach[1] - body.size_m[1] / 2) if body.shape == "box" else math.hypot(x, y) + cut.radius_m - body.radius_m
            beside = math.hypot(x, y) - cut.radius_m > body.radius_m if body.shape != "box" else False
            if beside:
                continue
            if straight and inside < 0 and abs(z) + half <= cut.height_m / 2 + 1e-9:
                holes.append([x * 1000, y * 1000, cut.radius_m * 1000])
                continue
        if body.shape == "cone":
            continue  # A frame arm runs into its drilled pad; the bolt holes are the pad's.
        raise KeyError("cut")
    return holes


def bounds(part: CatalogPart) -> tuple[list[float], list[float]]:
    points = [p for s in part.solids if s.operation != "cut" for p in s.mesh().vertices]
    return [min(p[i] for p in points) * 1000 for i in range(3)], [max(p[i] for p in points) * 1000 for i in range(3)]


def _tidy(value: Any) -> Any:
    if isinstance(value, float):
        value = round(value, 4)
        return int(value) if value == int(value) else value
    if isinstance(value, dict):
        return {k: _tidy(v) for k, v in value.items()}
    return [_tidy(v) for v in value] if isinstance(value, (list, tuple)) else value


PRINTED_IDS = {"printed_gusset_": "corner_gusset", "printed_cable_clip_": "cable_clip",
               "printed_motor_plate_": "motor_mount_plate", "printed_foot_": "foot_pad"}


def recipe(part: CatalogPart) -> dict[str, Any] | None:
    """How to draw this part, or None when its own mesh is the best picture there is."""
    # Printed parts made in code, not through the editor, carry no builder: go by their id.
    builder = str(part.parameters.get("builder") or next((b for i, b in PRINTED_IDS.items() if part.id.startswith(i)), ""))
    known = part.parameters
    if builder in OWN_SHAPE or known.get("loft_recipe") or known.get("mesh_source") or not part.solids:
        return None  # A custom shape, or a maker's own mesh.
    # A part that was cut or added to afterwards no longer looks like the catalogue's.
    changed = "tactile_patches" in known or (builder not in CUT_IN_CATALOGUE and any(s.operation == "cut" for s in part.solids))
    for draw in (None if changed else RECIPES.get(builder), None if part.display_mesh is not None else plain):
        if draw is None:
            continue
        made = Recipe(part)
        try:
            draw(made)
        except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
            continue  # A variant the recipe does not know: use the next best picture.
        return _tidy(made.done())
    return None


_cache: dict[str, tuple[str, dict[str, Any]] | None] = {}


def look(part: CatalogPart) -> tuple[str, dict[str, Any]] | None:
    """The recipe with a short name, so a scene with forty equal screws sends one."""
    known = hashlib.sha256(json.dumps([
        part.parameters, part.material, part.display_mesh is not None,
        [s.model_dump(mode="json") for s in part.solids],
    ], default=str, sort_keys=True).encode()).hexdigest()
    if known not in _cache:
        if len(_cache) > 512:
            _cache.clear()
        made = recipe(part)
        _cache[known] = None if made is None else (hashlib.sha256(json.dumps(made).encode()).hexdigest()[:16], made)
    return _cache[known]
