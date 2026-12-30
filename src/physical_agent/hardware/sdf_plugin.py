"""Compiling an equation-defined shape into a MuJoCo SDF collision plugin.

Franklin describes a shape as a signed distance function, and MuJoCo 3 accepts
signed distance functions as a first-class geom type — ``mjGEOM_SDF``, supplied
by a plugin declaring ``mjPLUGIN_SDF``. The two halves fit exactly:

    Franklin              MuJoCo plugin ABI
    field.evaluate   ->   sdf_distance / sdf_staticdistance
    field gradient   ->   sdf_gradient
    field.lower/upper->   sdf_aabb

so the only thing standing between them is that the plugin ABI is C. This
module closes that gap by *generating* the C: it walks a recipe and emits a
translation unit implementing the plugin, compiles it with the system compiler,
and hands back a library MuJoCo can load.

Why generate rather than interpret. A generic interpreter plugin would have to
walk a tree of heap nodes for every distance query, and a collision solver makes
millions of them; the generated form is straight-line arithmetic the C compiler
can inline and vectorise. It also means the shape ships as a shared library with
no dependency on Python at all, which is what makes it usable from a MuJoCo
process that has never heard of Franklin.

The correctness obligation is severe and worth stating plainly: two independent
implementations of the same equation now exist, one in NumPy and one in C, and a
disagreement between them is a wrong contact force rather than a crash. So the
generator is paired with :func:`verify`, which samples both and reports the
worst disagreement in metres. Nothing here should be trusted without it.
"""

from __future__ import annotations

from ..harness_gate import gated

import ctypes
import hashlib
import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from .implicit import Field, from_recipe

#: Operations the emitter can translate. Deliberately a subset: an op absent
#: here raises rather than being approximated, for the same reason
#: ``from_recipe`` refuses unknown ops — a silently dropped combinator produces
#: a shape that is plausible and wrong, and here it would be wrong *inside the
#: physics engine*, where it becomes a contact force nobody can trace back.
SUPPORTED = frozenset({
    "sphere", "box", "rounded_box", "cylinder", "capsule", "torus", "plane",
    "union", "intersection", "difference",
    "smooth_union", "smooth_intersection", "smooth_difference",
    "shell", "offset", "translate", "rotate", "scale", "mirror",
    "repeat", "polar", "waves", "warp", "loft", "taper",
})


class _Emitter:
    """Walks a recipe and emits C statements computing the distance."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self._n = 0

    def _tmp(self, prefix: str = "v") -> str:
        self._n += 1
        return f"{prefix}{self._n}"

    def _point(self, expr_x: str, expr_y: str, expr_z: str) -> str:
        name = self._tmp("p")
        self.lines.append(
            f"  const T {name}[3] = {{{expr_x}, {expr_y}, {expr_z}}};")
        return name

    # -- primitives ---------------------------------------------------- #

    def _sphere(self, r: dict[str, Any], p: str) -> str:
        cx, cy, cz = (float(v) for v in r["centre"])
        v = self._tmp()
        self.lines.append(
            f"  const T {v} = sqrt(({p}[0]-({cx!r}))*({p}[0]-({cx!r})) + "
            f"({p}[1]-({cy!r}))*({p}[1]-({cy!r})) + "
            f"({p}[2]-({cz!r}))*({p}[2]-({cz!r}))) - {float(r['radius_m'])!r};")
        return v

    def _box_core(self, p: str, half: tuple[float, float, float],
                  centre: tuple[float, float, float]) -> str:
        """|p-c| - half, then the exact-outside / negative-inside combination."""
        q = self._tmp("q")
        self.lines.append(
            f"  const T {q}[3] = {{"
            f"fabs({p}[0]-({centre[0]!r})) - {half[0]!r}, "
            f"fabs({p}[1]-({centre[1]!r})) - {half[1]!r}, "
            f"fabs({p}[2]-({centre[2]!r})) - {half[2]!r}}};")
        v = self._tmp()
        self.lines.append(
            f"  const T {v} = sqrt("
            f"fmax({q}[0],0.0)*fmax({q}[0],0.0) + "
            f"fmax({q}[1],0.0)*fmax({q}[1],0.0) + "
            f"fmax({q}[2],0.0)*fmax({q}[2],0.0)) + "
            f"fmin(fmax({q}[0], fmax({q}[1], {q}[2])), 0.0);")
        return v

    def _box(self, r: dict[str, Any], p: str) -> str:
        size = tuple(float(v) / 2.0 for v in r["size_m"])
        centre = tuple(float(v) for v in r["centre"])
        return self._box_core(p, size, centre)  # type: ignore[arg-type]

    def _rounded_box(self, r: dict[str, Any], p: str) -> str:
        radius = float(r["radius_m"])
        half = tuple(float(v) / 2.0 - radius for v in r["size_m"])
        centre = tuple(float(v) for v in r["centre"])
        inner = self._box_core(p, half, centre)  # type: ignore[arg-type]
        v = self._tmp()
        self.lines.append(f"  const T {v} = {inner} - {radius!r};")
        return v

    def _cylinder(self, r: dict[str, Any], p: str) -> str:
        axis = r.get("axis", "z")
        index = {"x": 0, "y": 1, "z": 2}[axis]
        lateral = [i for i in (0, 1, 2) if i != index]
        centre = tuple(float(v) for v in r["centre"])
        radius = float(r["radius_m"])
        half = float(r["height_m"]) / 2.0
        rad = self._tmp("rad")
        self.lines.append(
            f"  const T {rad} = sqrt("
            f"({p}[{lateral[0]}]-({centre[lateral[0]]!r}))*"
            f"({p}[{lateral[0]}]-({centre[lateral[0]]!r})) + "
            f"({p}[{lateral[1]}]-({centre[lateral[1]]!r}))*"
            f"({p}[{lateral[1]}]-({centre[lateral[1]]!r}))) - {radius!r};")
        ax = self._tmp("ax")
        self.lines.append(
            f"  const T {ax} = fabs({p}[{index}]-({centre[index]!r})) "
            f"- {half!r};")
        v = self._tmp()
        self.lines.append(
            f"  const T {v} = sqrt(fmax({rad},0.0)*fmax({rad},0.0) + "
            f"fmax({ax},0.0)*fmax({ax},0.0)) + fmin(fmax({rad},{ax}), 0.0);")
        return v

    def _capsule(self, r: dict[str, Any], p: str) -> str:
        a = tuple(float(v) for v in r["start"])
        b = tuple(float(v) for v in r["end"])
        span = tuple(b[i] - a[i] for i in range(3))
        length_sq = sum(s * s for s in span) or 1.0
        t = self._tmp("t")
        self.lines.append(
            f"  T {t} = ((({p}[0]-({a[0]!r}))*({span[0]!r}) + "
            f"({p}[1]-({a[1]!r}))*({span[1]!r}) + "
            f"({p}[2]-({a[2]!r}))*({span[2]!r})) / {length_sq!r});")
        self.lines.append(f"  {t} = fmin(fmax({t}, 0.0), 1.0);")
        v = self._tmp()
        self.lines.append(
            f"  const T {v} = sqrt("
            + " + ".join(
                f"(({p}[{i}]-({a[i]!r})) - {t}*({span[i]!r}))*"
                f"(({p}[{i}]-({a[i]!r})) - {t}*({span[i]!r}))"
                for i in range(3))
            + f") - {float(r['radius_m'])!r};")
        return v

    def _torus(self, r: dict[str, Any], p: str) -> str:
        c = tuple(float(v) for v in r["centre"])
        major, minor = float(r["major_m"]), float(r["minor_m"])
        rad = self._tmp("rad")
        self.lines.append(
            f"  const T {rad} = sqrt("
            f"({p}[0]-({c[0]!r}))*({p}[0]-({c[0]!r})) + "
            f"({p}[1]-({c[1]!r}))*({p}[1]-({c[1]!r}))) - {major!r};")
        v = self._tmp()
        self.lines.append(
            f"  const T {v} = sqrt({rad}*{rad} + "
            f"({p}[2]-({c[2]!r}))*({p}[2]-({c[2]!r}))) - {minor!r};")
        return v

    def _plane(self, r: dict[str, Any], p: str) -> str:
        n = np.asarray(r["normal"], dtype=np.float64)
        n = n / (float(np.linalg.norm(n)) or 1.0)
        v = self._tmp()
        self.lines.append(
            f"  const T {v} = {p}[0]*({float(n[0])!r}) + "
            f"{p}[1]*({float(n[1])!r}) + {p}[2]*({float(n[2])!r}) "
            f"- {float(r.get('offset_m', 0.0))!r};")
        return v

    # -- combinators ---------------------------------------------------- #

    def _smooth_min(self, a: str, b: str, blend: float) -> str:
        """Matches ``_smooth_min``: h = clip(.5+.5(b-a)/k); b(1-h)+ah - kh(1-h)."""
        h = self._tmp("h")
        self.lines.append(
            f"  T {h} = 0.5 + 0.5*(({b}) - ({a})) / {blend!r};")
        self.lines.append(f"  {h} = fmin(fmax({h}, 0.0), 1.0);")
        v = self._tmp()
        self.lines.append(
            f"  const T {v} = ({b})*(1.0-{h}) + ({a})*{h} "
            f"- {blend!r}*{h}*(1.0-{h});")
        return v

    @gated("physical_agent.hardware.sdf_plugin._Emitter.emit")
    def emit(self, recipe: dict[str, Any], p: str) -> str:
        op = recipe.get("op")
        if op not in SUPPORTED:
            raise ValueError(
                f"the SDF plugin emitter has no C translation for {op!r}. "
                "Refusing rather than approximating it: an approximated "
                "operation here becomes a wrong contact force inside the "
                "physics engine, which surfaces as a balance or torque failure "
                "far from its cause. Mesh this field instead, or add the "
                "translation.")

        leaf = {"sphere": self._sphere, "box": self._box,
                "rounded_box": self._rounded_box, "cylinder": self._cylinder,
                "capsule": self._capsule, "torus": self._torus,
                "plane": self._plane}
        if op in leaf:
            return leaf[op](recipe, p)

        if op in ("union", "intersection", "smooth_union",
                  "smooth_intersection"):
            values = [self.emit(part, p) for part in recipe["of"]]
            acc = values[0]
            for nxt in values[1:]:
                v = self._tmp()
                if op == "union":
                    self.lines.append(
                        f"  const T {v} = fmin({acc}, {nxt});")
                elif op == "intersection":
                    self.lines.append(
                        f"  const T {v} = fmax({acc}, {nxt});")
                elif op == "smooth_union":
                    v = self._smooth_min(acc, nxt, float(recipe["blend_m"]))
                else:
                    # smooth intersection is -smooth_min(-a, -b)
                    na, nb = self._tmp(), self._tmp()
                    self.lines.append(f"  const T {na} = -({acc});")
                    self.lines.append(f"  const T {nb} = -({nxt});")
                    inner = self._smooth_min(na, nb, float(recipe["blend_m"]))
                    v = self._tmp()
                    self.lines.append(f"  const T {v} = -({inner});")
                acc = v
            return acc

        if op in ("difference", "smooth_difference"):
            values = [self.emit(part, p) for part in recipe["of"]]
            acc = values[0]
            for nxt in values[1:]:
                if op == "difference":
                    v = self._tmp()
                    self.lines.append(
                        f"  const T {v} = fmax({acc}, -({nxt}));")
                else:
                    na, nb = self._tmp(), self._tmp()
                    self.lines.append(f"  const T {na} = -({acc});")
                    self.lines.append(f"  const T {nb} = {nxt};")
                    inner = self._smooth_min(na, nb, float(recipe["blend_m"]))
                    v = self._tmp()
                    self.lines.append(f"  const T {v} = -({inner});")
                acc = v
            return acc

        # -- unary -------------------------------------------------------
        if op == "shell":
            inner = self.emit(recipe["of"], p)
            v = self._tmp()
            self.lines.append(
                f"  const T {v} = fabs({inner}) "
                f"- {float(recipe['wall_m']) / 2.0!r};")
            return v

        if op == "offset":
            inner = self.emit(recipe["of"], p)
            v = self._tmp()
            self.lines.append(
                f"  const T {v} = {inner} - {float(recipe['distance_m'])!r};")
            return v

        if op == "translate":
            d = tuple(float(x) for x in recipe["delta"])
            q = self._point(f"{p}[0]-({d[0]!r})", f"{p}[1]-({d[1]!r})",
                            f"{p}[2]-({d[2]!r})")
            return self.emit(recipe["of"], q)

        if op == "rotate":
            axis, angle = recipe["axis"], float(recipe["angle_rad"])
            # implicit.rotate builds its matrix from the NEGATED angle, so the
            # point is carried into the shape's frame. Matching the sign here
            # is not cosmetic: a symmetric test shape cannot detect getting it
            # wrong, which is exactly how it survived the first check.
            c, s = math.cos(-angle), math.sin(-angle)
            # p @ m.T, matching implicit.rotate
            if axis == "x":
                q = self._point(f"{p}[0]",
                                f"{c!r}*{p}[1] + {-s!r}*{p}[2]",
                                f"{s!r}*{p}[1] + {c!r}*{p}[2]")
            elif axis == "y":
                q = self._point(f"{c!r}*{p}[0] + {s!r}*{p}[2]",
                                f"{p}[1]",
                                f"{-s!r}*{p}[0] + {c!r}*{p}[2]")
            else:
                q = self._point(f"{c!r}*{p}[0] + {-s!r}*{p}[1]",
                                f"{s!r}*{p}[0] + {c!r}*{p}[1]",
                                f"{p}[2]")
            return self.emit(recipe["of"], q)

        if op == "scale":
            f = tuple(float(x) for x in recipe["factors"])
            smallest = min(abs(x) for x in f) or 1.0
            q = self._point(f"{p}[0]/({f[0]!r})", f"{p}[1]/({f[1]!r})",
                            f"{p}[2]/({f[2]!r})")
            inner = self.emit(recipe["of"], q)
            v = self._tmp()
            self.lines.append(f"  const T {v} = {inner} * {smallest!r};")
            return v

        if op == "mirror":
            index = {"x": 0, "y": 1, "z": 2}[recipe["axis"]]
            parts = [f"{p}[0]", f"{p}[1]", f"{p}[2]"]
            parts[index] = f"fabs({p}[{index}])"
            q = self._point(*parts)
            return self.emit(recipe["of"], q)

        if op == "repeat":
            axes = []
            for i in range(3):
                step, count = float(recipe["spacing"][i]), int(recipe["counts"][i])
                if step == 0.0 or count == 1:
                    axes.append(f"{p}[{i}]")
                    continue
                half = 0.5 if count % 2 == 0 else 0.0
                limit = (count - 1) / 2.0
                axes.append(f"{p}[{i}] - {step!r}*fmin(fmax(floor({p}[{i}]/{step!r}"
                            f" + {0.5 - half!r}) + {half!r}, {-limit!r}), {limit!r})")
            return self.emit(recipe["of"], self._point(*axes))

        if op == "loft":
            spine, radii = recipe["spine"], recipe["radii_m"]
            parts = [{"op": "capsule", "start": spine[i], "end": spine[i + 1],
                      "radius_m": (radii[i] + radii[i + 1]) / 2.0}
                     for i in range(len(spine) - 1)]
            if len(parts) == 1:
                return self.emit(parts[0], p)
            blend = float(recipe.get("blend_m", 0.0))
            return self.emit({"op": "smooth_union" if blend > 0 else "union",
                              "of": parts, "blend_m": blend}, p)

        if op == "taper":
            index = {"x": 0, "y": 1, "z": 2}[recipe["along"]]
            base = from_recipe(recipe["of"])
            low = float(base.lower[index])
            span = (float(base.upper[index]) - low) or 1.0
            start, end = float(recipe["start"]), float(recipe["end"])
            k = self._tmp("k")
            self.lines.append(f"  const T {k} = {start!r} + {end - start!r}*"
                              f"fmin(fmax(({p}[{index}] - ({low!r}))/{span!r}, 0.0), 1.0);")
            inner = self.emit(recipe["of"], self._point(
                *(f"{p}[{i}]" if i == index else f"{p}[{i}]/{k}" for i in range(3))))
            v = self._tmp()
            self.lines.append(f"  const T {v} = {inner}*fmin({k}, 1.0);")
            return v

        if op == "polar":
            sector = 2.0 * math.pi / int(recipe["count"])
            t, c, s = self._tmp("t"), self._tmp("c"), self._tmp("s")
            self.lines.append(f"  const T {t} = floor(atan2({p}[1], {p}[0])"
                              f"/{sector!r} + 0.5)*{sector!r};")
            self.lines.append(f"  const T {c} = cos({t}), {s} = sin({t});")
            q = self._point(f"{c}*{p}[0] + {s}*{p}[1]", f"{c}*{p}[1] - {s}*{p}[0]",
                            f"{p}[2]")
            return self.emit(recipe["of"], q)

        def phase(k: list[float]) -> str:
            return (f"sin(({float(k[0])!r})*{p}[0] + ({float(k[1])!r})*{p}[1] + "
                    f"({float(k[2])!r})*{p}[2] + ({float(k[3])!r}))")

        if op == "waves":
            inner = self.emit(recipe["of"], p)
            v = self._tmp()
            self.lines.append(f"  T {v} = {inner};")
            rows = [[float(x) for x in term] for term in recipe["terms"]]
            if rows:
                table = self._tmp("w")
                columns = ", ".join("{" + ", ".join(repr(row[i]) for row in rows) + "}"
                                    for i in range(5))
                self.lines.append(f"  static const double {table}[5][{len(rows)}] = {{{columns}}};")
                self.lines.append(f"  {v} -= waves({table}[0], {len(rows)}, {p});")
            return v

        if op == "warp":
            q = self._tmp("p")
            self.lines.append(f"  T {q}[3] = {{{p}[0], {p}[1], {p}[2]}};")
            for term in recipe["terms"]:
                w = self._tmp("w")
                self.lines.append(f"  const T {w} = {phase(term[3:])};")
                self.lines.extend(f"  {q}[{i}] += ({float(term[i])!r})*{w};"
                                  for i in range(3) if term[i])
            return self.emit(recipe["of"], q)

        raise ValueError(f"unreachable: {op!r} is in SUPPORTED but unhandled")


_TEMPLATE = """// Generated by Franklin from an equation-defined shape.
// Recipe digest: {digest}
#include <math.h>
#include <stddef.h>
#include <mujoco/mjplugin.h>
#include <mujoco/mujoco.h>

// A sum of a*sin(k.p + s), several waves at a time, with its slope on request.
// The series are good to about 1e-9 of each wave's height.
#if defined(__x86_64__) && defined(__GNUC__) && !defined(__clang__)
__attribute__((target_clones("arch=haswell", "avx", "default")))
#endif
static double wave_sum(const double* w, int n, double x, double y, double z, double* g) {{
  double f = 0, u = 0, v = 0, q = 0;
  const double *a = w, *i = w + n, *j = w + 2*n, *k = w + 3*n, *s = w + 4*n;
#pragma omp simd reduction(+:f,u,v,q)
  for (int m = 0; m < n; m++) {{
    const double t = i[m]*x + j[m]*y + k[m]*z + s[m], h = floor(t*0.3183098861837907 + 0.5);
    const double r = (t - h*3.141592653589793) - h*1.2246467991473532e-16, e = r*r;
    const double c = a[m]*(1 - 2*(h - 2*floor(0.5*h)));
    f += c*r*(1 + e*(-1.0/6 + e*(1.0/120 + e*(-1.0/5040 + e*(1.0/362880 + e*(-1.0/39916800 + e*(1.0/6227020800.0)))))));
    const double o = c*(1 + e*(-1.0/2 + e*(1.0/24 + e*(-1.0/720 + e*(1.0/40320 + e*(-1.0/3628800 + e*(1.0/479001600.0
         + e*(-1.0/87178291200.0))))))));
    u += o*i[m]; v += o*j[m]; q += o*k[m];
  }}
  if (g) {{ g[0] = u; g[1] = v; g[2] = q; }}
  return f;
}}
static inline double waves(const double* w, int n, const double p[3]) {{ return wave_sum(w, n, p[0], p[1], p[2], NULL); }}

// Compiled as C++ the equation is written once and worked out twice: with plain
// numbers for the distance, and with numbers that carry their own slope for the
// exact direction. A machine with only a C compiler gets the direction by
// stepping either side instead, which is about four times slower.
#ifdef __cplusplus
struct Sloped {{ double v, x, y, z; Sloped() {{}} Sloped(double a) : v(a), x(0), y(0), z(0) {{}}
  Sloped(double a, double b, double c, double d) : v(a), x(b), y(c), z(d) {{}} }};
typedef const Sloped& In;
static inline Sloped times(In a, double v, double k) {{ return Sloped(v, a.x*k, a.y*k, a.z*k); }}
static inline Sloped operator+(In a, In b) {{ return Sloped(a.v+b.v, a.x+b.x, a.y+b.y, a.z+b.z); }}
static inline Sloped operator-(In a, In b) {{ return Sloped(a.v-b.v, a.x-b.x, a.y-b.y, a.z-b.z); }}
static inline Sloped operator*(In a, In b) {{ return Sloped(a.v*b.v, a.x*b.v+a.v*b.x, a.y*b.v+a.v*b.y, a.z*b.v+a.v*b.z); }}
static inline Sloped operator+(In a, double b) {{ return Sloped(a.v+b, a.x, a.y, a.z); }}
static inline Sloped operator+(double b, In a) {{ return a + b; }}
static inline Sloped operator-(In a, double b) {{ return a + -b; }}
static inline Sloped operator-(In a) {{ return times(a, -a.v, -1); }}
static inline Sloped operator-(double b, In a) {{ return times(a, b - a.v, -1); }}
static inline Sloped operator*(In a, double b) {{ return times(a, a.v*b, b); }}
static inline Sloped operator*(double b, In a) {{ return a * b; }}
static inline Sloped operator/(In a, double b) {{ return times(a, a.v/b, 1/b); }}
static inline Sloped operator/(In a, In b) {{ const double q = a.v/b.v, k = 1/b.v; return Sloped(q, (a.x-q*b.x)*k, (a.y-q*b.y)*k, (a.z-q*b.z)*k); }}
static inline Sloped& operator+=(Sloped& a, In b) {{ return a = a + b; }}
static inline Sloped& operator-=(Sloped& a, In b) {{ return a = a - b; }}
static inline Sloped sqrt(In a) {{ const double r = ::sqrt(a.v); return times(a, r, r > 0 ? 0.5/r : 0); }}
static inline Sloped fabs(In a) {{ return a.v < 0 ? -a : a; }}
static inline Sloped fmin(In a, In b) {{ return b.v < a.v ? b : a; }}
static inline Sloped fmax(In a, In b) {{ return b.v > a.v ? b : a; }}
static inline Sloped fmin(In a, double b) {{ return b < a.v ? Sloped(b) : a; }}
static inline Sloped fmax(In a, double b) {{ return b > a.v ? Sloped(b) : a; }}
static inline Sloped sin(In a) {{ return times(a, ::sin(a.v), ::cos(a.v)); }}
static inline Sloped cos(In a) {{ return times(a, ::cos(a.v), -::sin(a.v)); }}
static inline Sloped floor(In a) {{ return Sloped(::floor(a.v)); }}
static inline Sloped atan2(In a, In b) {{ const double k = a.v*a.v + b.v*b.v, i = k > 0 ? 1/k : 0;
  return Sloped(::atan2(a.v, b.v), (a.x*b.v-b.x*a.v)*i, (a.y*b.v-b.y*a.v)*i, (a.z*b.v-b.z*a.v)*i); }}
static inline Sloped waves(const double* w, int n, const Sloped p[3]) {{
  double g[3]; const double f = wave_sum(w, n, p[0].v, p[1].v, p[2].v, g);
  return Sloped(f, g[0]*p[0].x + g[1]*p[1].x + g[2]*p[2].x, g[0]*p[0].y + g[1]*p[1].y + g[2]*p[2].y,
                g[0]*p[0].z + g[1]*p[1].z + g[2]*p[2].z);
}}
template <class T>
#else
typedef double T;
#endif
static T shape(const T p0[3]) {{
{body}
  return {result};
}}

#ifdef __cplusplus
extern "C" {{
#endif
double {symbol}_field(const double p0[3]) {{ return shape(p0); }}

double {symbol}_slope(const double p0[3], double g[3]) {{
#ifdef __cplusplus
  const Sloped p[3] = {{Sloped(p0[0], 1, 0, 0), Sloped(p0[1], 0, 1, 0), Sloped(p0[2], 0, 0, 1)}};
  const Sloped f = shape(p);
  g[0] = f.x; g[1] = f.y; g[2] = f.z;
  return f.v;
#else
  const double h = 1e-6;
  for (int i = 0; i < 3; i++) {{
    double a[3] = {{p0[0], p0[1], p0[2]}}, b[3] = {{p0[0], p0[1], p0[2]}};
    a[i] += h; b[i] -= h;
    g[i] = (shape(a) - shape(b)) / (2.0*h);
  }}
  return shape(p0);
#endif
}}
#ifdef __cplusplus
}}
#endif

static mjtNum sdf_distance(const mjtNum point[3], const mjData* d, int inst) {{
  (void)d; (void)inst;
  const double p[3] = {{point[0], point[1], point[2]}};
  return {symbol}_field(p);
}}

static mjtNum sdf_staticdistance(const mjtNum point[3], const mjtNum* attr) {{
  (void)attr;
  const double p[3] = {{point[0], point[1], point[2]}};
  return {symbol}_field(p);
}}

static void sdf_gradient(mjtNum g[3], const mjtNum point[3],
                         const mjData* d, int inst) {{
  (void)d; (void)inst;
  const double p[3] = {{point[0], point[1], point[2]}};
  double slope[3];
  {symbol}_slope(p, slope);
  g[0] = slope[0]; g[1] = slope[1]; g[2] = slope[2];
}}

static void sdf_attribute(mjtNum attr[], const char* name[],
                          const char* value[]) {{
  (void)attr; (void)name; (void)value;
}}

// MuJoCo wants centre then half-extent. The bounds come from the field's own
// declared extent, padded, because a bound that clips the surface silently
// deletes contact.
static void sdf_aabb(mjtNum aabb[6], const mjtNum* attr) {{
  (void)attr;
  aabb[0] = {cx!r}; aabb[1] = {cy!r}; aabb[2] = {cz!r};
  aabb[3] = {hx!r}; aabb[4] = {hy!r}; aabb[5] = {hz!r};
}}

static int nstate(const mjModel* m, int inst) {{ (void)m; (void)inst; return 0; }}
static int plugin_init(const mjModel* m, mjData* d, int inst) {{
  (void)m; (void)d; (void)inst; return 0;
}}
static void plugin_reset(const mjModel* m, mjtNum* state, void* data, int inst) {{
  (void)m; (void)state; (void)data; (void)inst;
}}
static void plugin_compute(const mjModel* m, mjData* d, int inst, int cap) {{
  (void)m; (void)d; (void)inst; (void)cap;
}}

mjPLUGIN_LIB_INIT({symbol}) {{
  mjpPlugin plugin;
  mjp_defaultPlugin(&plugin);
  plugin.name = "{name}";
  plugin.capabilityflags |= mjPLUGIN_SDF;
  plugin.nattribute = 0;
  plugin.attributes = NULL;
  plugin.nstate = nstate;
  plugin.init = plugin_init;
  plugin.reset = plugin_reset;
  plugin.compute = plugin_compute;
  plugin.sdf_distance = sdf_distance;
  plugin.sdf_staticdistance = sdf_staticdistance;
  plugin.sdf_gradient = sdf_gradient;
  plugin.sdf_attribute = sdf_attribute;
  plugin.sdf_aabb = sdf_aabb;
  mjp_registerPlugin(&plugin);
}}
"""


@gated("sdf_plugin.emit_c")
def emit_c(field: Field, *, name: str, pad: float = 1.15) -> str:
    """Translate a field's recipe into a complete MuJoCo SDF plugin in C."""

    if not field.recipe:
        raise ValueError(
            "this field carries no recipe, so there is nothing to compile. "
            "Only fields built from the implicit constructors can become a "
            "plugin; one wrapping an arbitrary Python callable cannot cross "
            "into C.")

    emitter = _Emitter()
    result = emitter.emit(field.recipe, "p0")
    lower = np.asarray(field.lower, dtype=np.float64)
    upper = np.asarray(field.upper, dtype=np.float64)
    centre = (lower + upper) / 2.0
    half = np.maximum((upper - lower) / 2.0 * pad, 1e-4)
    digest = hashlib.sha256(
        repr(sorted(field.recipe.items())).encode()).hexdigest()[:16]

    symbol = "franklin_" + "".join(
        ch if ch.isalnum() else "_" for ch in name)
    return _TEMPLATE.format(
        digest=digest, name=name, symbol=symbol, body="\n".join(emitter.lines), result=result,
        cx=float(centre[0]), cy=float(centre[1]), cz=float(centre[2]),
        hx=float(half[0]), hy=float(half[1]), hz=float(half[2]))


@gated("physical_agent.hardware.sdf_plugin.build")
def build(field: Field, *, name: str, directory: str | Path | None = None,
          compiler: str | None = None) -> dict[str, Any]:
    """Emit, compile and report — the whole path from equation to ``.so``."""

    import mujoco

    cxx = None if compiler else shutil.which("c++") or shutil.which("g++")
    cc = compiler or cxx or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        return {"schema": "franklin.sdf_plugin.build.v1", "ok": False,
                "detail": "no C compiler found; install cc or gcc"}

    out_dir = Path(directory) if directory else Path(tempfile.mkdtemp())
    out_dir.mkdir(parents=True, exist_ok=True)
    source = out_dir / f"{name.replace('.', '_')}.c"
    library = out_dir / f"lib{name.replace('.', '_')}.so"
    source.write_text(emit_c(field, name=name))

    include = Path(mujoco.__file__).parent / "include"
    # The wheel ships a versioned object (libmujoco.so.3.10.0) with no
    # unversioned symlink, so -lmujoco finds nothing. Link the actual file.
    candidates = sorted(Path(mujoco.__file__).parent.glob("libmujoco.so*"))
    if not candidates:
        return {"schema": "franklin.sdf_plugin.build.v1", "ok": False,
                "detail": "no libmujoco shared object found beside the module"}
    command = [cc, "-O3", "-fno-math-errno", "-fopenmp-simd", "-fPIC", "-shared", "-o", str(library),
               *(["-x", "c++", str(source), "-x", "none"] if cxx else [str(source)]),
               f"-I{include}", str(candidates[-1]), "-lm",
               f"-Wl,-rpath,{Path(mujoco.__file__).parent}"]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        return {"schema": "franklin.sdf_plugin.build.v1", "ok": False,
                "source": str(source), "command": " ".join(command),
                "stderr": proc.stderr[-2000:],
                "detail": "the generated C did not compile"}

    return {
        "schema": "franklin.sdf_plugin.build.v1", "ok": True,
        "name": name, "source": str(source), "library": str(library),
        "bytes": library.stat().st_size,
        "source_lines": len(source.read_text().splitlines()),
        "detail": (f"compiled {name} to a {library.stat().st_size / 1024:.0f} kB "
                   "shared library implementing mjPLUGIN_SDF"),
    }


def load(library: str | Path) -> dict[str, Any]:
    """Register the plugin with MuJoCo in this process."""

    import mujoco

    before = mujoco.mjp_pluginCount() if hasattr(mujoco, "mjp_pluginCount") else None
    mujoco.mj_loadPluginLibrary(str(library))
    after = mujoco.mjp_pluginCount() if hasattr(mujoco, "mjp_pluginCount") else None
    return {"schema": "franklin.sdf_plugin.load.v1", "ok": True,
            "library": str(library), "plugins_before": before,
            "plugins_after": after,
            "detail": f"loaded {Path(library).name} into the MuJoCo plugin registry"}


@gated("sdf_plugin.verify")
def verify(field: Field, library: str | Path, *, samples: int = 4000,
           seed: int = 0) -> dict[str, Any]:
    """Sample both implementations and report the worst disagreement.

    This is the whole safety argument for the module. Two independent
    evaluations of one equation now exist — NumPy and compiled C — and if they
    diverge the physics engine silently uses the wrong one. A build that has
    not been through this should not be attached to a geom.
    """

    handle = ctypes.CDLL(str(library))
    symbol = "franklin_" + "".join(
        ch if ch.isalnum() else "_" for ch in Path(library).stem[3:]) + "_field"
    # The library stem is lib<symbol-ish>; recover the exported evaluator.
    exported = [n for n in (symbol, Path(library).stem[3:] + "_field")
                if hasattr(handle, n)]
    if not exported:
        raise ValueError(
            f"{Path(library).name} exports no evaluator to verify against; "
            "it was not built by this module")
    fn = getattr(handle, exported[0])
    fn.restype = ctypes.c_double
    fn.argtypes = [ctypes.POINTER(ctypes.c_double * 3)]

    rng = np.random.default_rng(seed)
    lower = np.asarray(field.lower, dtype=np.float64)
    upper = np.asarray(field.upper, dtype=np.float64)
    span = upper - lower
    points = lower - 0.1 * span + rng.random((samples, 3)) * (1.2 * span)

    reference = field.evaluate(points)
    compiled = np.empty(samples, dtype=np.float64)
    buffer = (ctypes.c_double * 3)()
    for i, point in enumerate(points):
        buffer[0], buffer[1], buffer[2] = point
        compiled[i] = fn(ctypes.byref(buffer))

    error = np.abs(compiled - reference)
    worst = int(np.argmax(error))
    agree = float(np.max(error)) < 1e-9

    return {
        "schema": "franklin.sdf_plugin.verify.v1", "ok": agree,
        "samples": samples,
        "worst_error_m": float(np.max(error)),
        "mean_error_m": float(np.mean(error)),
        "worst_point_m": [float(v) for v in points[worst]],
        "reference_m": float(reference[worst]),
        "compiled_m": float(compiled[worst]),
        "detail": (
            f"C and NumPy agree to {float(np.max(error)):.3g} m over {samples} "
            "samples; the compiled plugin computes the same shape"
            if agree else
            f"the compiled plugin DISAGREES with the field by up to "
            f"{float(np.max(error)):.3g} m at "
            f"{[round(float(v), 4) for v in points[worst]]} — do not attach "
            "this to a geom, the physics would use the wrong surface"),
    }
