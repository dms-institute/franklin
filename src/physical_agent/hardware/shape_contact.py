"""Equation-defined shapes as fast MuJoCo contact shapes, for any world.

A recipe from :mod:`.implicit` goes in and MuJoCo geoms come out::

    shapes = Shapes("build")
    body = shapes.geom({"op": "sphere", "radius_m": 0.03, "centre": [0, 0, 0]})

or a whole world at once with :func:`world`. Each recipe takes the cheapest
route that is still the same shape:

* a ball, box, cylinder or capsule becomes MuJoCo's own exact one
  (:func:`simple`), when it matches to within ``tolerance_m``;
* anything else is compiled by :mod:`.sdf_plugin`, and contacts are found by
  ``shape_contact.cpp`` rather than by MuJoCo's random search.

``gap_m`` is the spacing of the points that search for contact. They only say
where to look: depth and direction always come from the equation. A feature
narrower than the gap on *both* shapes can still be missed.

The finder replaces MuJoCo's collision functions for this whole process, for
pairs that include one of these shapes. ``use(False)`` puts them back.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from . import implicit, sdf_plugin

#: Put this in every model. MuJoCo draws equation shapes with a very fine mesh of
#: its own, and by default clears a display flag for each of its millions of
#: boxes on every step, which can cost more than finding the contacts.
QUIET = '<visual><global bvactive="false"/></visual>'

#: Where compiled shapes are kept when the caller does not say.
CACHE = Path(os.environ.get("FRANKLIN_SHAPES") or Path.home() / ".cache/franklin/shapes")

_SOURCE = Path(__file__).with_suffix(".cpp")
_LOADED: dict[str, Path] = {}
_LAID: dict[str, tuple[float, int, int]] = {}
_FINDER: ctypes.CDLL | None = None


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:14]


def compiled(recipe: dict[str, Any], folder: str | Path) -> str:
    """Compile, check and load one recipe; returns the MuJoCo plugin's name."""

    folder = Path(folder)
    field = implicit.from_recipe(recipe)
    text = json.dumps(recipe, sort_keys=True)
    # The generator is part of the name, so an old library is never reused.
    maker = Path(sdf_plugin.__file__).read_text()
    name = "franklin.r" + _digest(text + maker)
    if name in _LOADED:
        return name
    library = folder / f"lib{name.replace('.', '_')}.so"
    if not library.exists():
        folder.mkdir(parents=True, exist_ok=True)
        report = sdf_plugin.build(field, name=name, directory=folder)
        if report["ok"]:
            report = sdf_plugin.verify(field, library, samples=400)
        if not report["ok"]:
            library.unlink(missing_ok=True)
            raise RuntimeError(report["detail"] + report.get("stderr", ""))
    sdf_plugin.load(library)
    _LOADED[name] = library
    return name


def finder(folder: str | Path) -> ctypes.CDLL:
    """The contact finder itself, compiled once per machine and MuJoCo version."""

    global _FINDER
    if _FINDER is not None:
        return _FINDER
    import mujoco

    home = Path(mujoco.__file__).parent
    core = sorted(home.glob("libmujoco.so*"))
    cxx = shutil.which("c++") or shutil.which("g++")
    if not core or cxx is None:
        raise RuntimeError("the contact finder needs a C++ compiler and libmujoco")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    library = folder / f"libshape_contact_{_digest(_SOURCE.read_text() + mujoco.__version__)}.so"
    if not library.exists():
        made = subprocess.run(
            [cxx, "-O3", "-fno-math-errno", "-fPIC", "-shared", "-o", str(library), str(_SOURCE),
             f"-I{home / 'include'}", str(core[-1]), f"-Wl,-rpath,{home}"],
            capture_output=True, text=True, timeout=180)
        if made.returncode:
            raise RuntimeError("the contact finder did not compile: " + made.stderr[-2000:])
    handle = ctypes.CDLL(str(library))
    three = ctypes.c_double * 3
    handle.franklin_shape_add.argtypes = [
        ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_double,
        three, three, ctypes.c_double, ctypes.c_int]
    _FINDER = handle
    return handle


def use(yes: bool = True) -> None:
    """Take over contact for these shapes, or hand it back to MuJoCo's search."""

    if _FINDER is not None:
        _FINDER.franklin_shape_use(int(yes))


def lay(recipe: dict[str, Any], folder: str | Path, *, gap_m: float | None = None,
        cells: int = 48) -> dict[str, Any]:
    """Get one recipe ready to touch things; returns its plugin name and points."""

    name = compiled(recipe, folder)
    field = implicit.from_recipe(recipe)
    size = max(b - a for a, b in zip(field.lower, field.upper, strict=True))
    gap = float(gap_m or min(max(size / 25.0, 0.002), 0.03))
    known = _LAID.get(name)
    if known is None or known[:2] != (gap, cells):
        library = ctypes.CDLL(str(_LOADED[name]))
        symbol = name.replace(".", "_")
        three = ctypes.c_double * 3
        count = finder(folder).franklin_shape_add(
            name.encode(),
            ctypes.cast(getattr(library, f"franklin_{symbol}_field"), ctypes.c_void_p),
            ctypes.cast(getattr(library, f"franklin_{symbol}_slope"), ctypes.c_void_p),
            implicit.slope_bound(recipe), three(*field.lower), three(*field.upper), gap, cells)
        if count <= 0:
            raise RuntimeError(f"no surface was found for {name}; is the shape empty?")
        known = _LAID[name] = (gap, cells, count)
    use()
    return {"name": name, "gap_m": gap, "points": known[2]}


def simple(recipe: dict[str, Any], tolerance_m: float = 1e-4) -> dict[str, Any] | None:
    """MuJoCo's own shape for this recipe, if one is within ``tolerance_m`` of it.

    Returns its type, size, place and ``error_m``, the most the two surfaces can
    differ; None if there is no such shape.
    """

    at, turn, error, grown = np.zeros(3), np.eye(3), 0.0, 0.0
    while True:
        op = recipe["op"]
        if op == "translate":
            at = at + turn @ np.asarray(recipe["delta"], dtype=float)
        elif op == "rotate":
            c, s = math.cos(recipe["angle_rad"]), math.sin(recipe["angle_rad"])
            turn = turn @ np.array({"x": [[1, 0, 0], [0, c, -s], [0, s, c]],
                                    "y": [[c, 0, s], [0, 1, 0], [-s, 0, c]],
                                    "z": [[c, -s, 0], [s, c, 0], [0, 0, 1]]}[recipe["axis"]])
        elif op == "offset":
            grown += float(recipe["distance_m"])
        elif op == "waves":
            error += sum(abs(float(t[0])) for t in recipe["terms"])
        else:
            break
        recipe = recipe["of"]
    round_only = op in ("sphere", "capsule")
    if op == "capsule":
        a, b = (np.asarray(recipe[k], dtype=float) for k in ("start", "end"))
        length = float(np.linalg.norm(b - a))
        if length == 0.0:
            return None
        z = (b - a) / length
        x = np.cross(z, [1.0, 0, 0] if abs(z[0]) < 0.7 else [0, 1.0, 0])
        x /= np.linalg.norm(x)
        centre, turn = (a + b) / 2, turn @ np.stack([x, np.cross(z, x), z], 1)
        at = at + turn @ np.stack([x, np.cross(z, x), z], 1).T @ centre
        kind, size = "capsule", [float(recipe["radius_m"]) + grown, length / 2]
    elif op in ("sphere", "box", "rounded_box", "cylinder"):
        at = at + turn @ np.asarray(recipe["centre"], dtype=float)
        if op == "sphere":
            kind, size = "sphere", [float(recipe["radius_m"]) + grown]
        elif op == "cylinder":
            kind, size = "cylinder", [float(recipe["radius_m"]), float(recipe["height_m"]) / 2]
            axis = recipe.get("axis", "z")
            if axis != "z":  # any turn that carries z onto the cylinder's axis
                turn = turn @ np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]] if axis == "x"
                                       else [[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=float)
        else:
            kind, size = "box", [float(v) / 2 for v in recipe["size_m"]]
            error += (math.sqrt(3) - 1) * float(recipe.get("radius_m", 0.0))
    else:
        return None
    if grown and not round_only:
        return None  # growing a box rounds it
    if error > tolerance_m or min(size) <= 0:
        return None
    return {"type": kind, "size": size, "pos": at.tolist(),
            "xyaxes": [*turn[:, 0].tolist(), *turn[:, 1].tolist()], "error_m": error}


def mass_of(recipe: dict[str, Any], density: float, *,
            across: int = 90) -> tuple[float, np.ndarray, np.ndarray]:
    """Mass, centre and inertia by counting small cubes inside the recipe."""

    field = implicit.from_recipe(recipe)
    low, high = np.asarray(field.lower), np.asarray(field.upper)
    step = float((high - low).max()) / across
    axes = [np.arange(a + step / 2, b, step) for a, b in zip(low, high, strict=True)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
    # A cube cut by the surface counts by how much of it is inside.
    share = np.clip(0.5 - field.evaluate(grid) / step, 0.0, 1.0)
    total = float(share.sum())
    centre = (grid * share[:, None]).sum(0) / total
    arm = grid - centre
    spread = (arm * share[:, None]).T @ arm
    mass = density * total * step**3
    inertia = mass / total * (np.trace(spread) * np.eye(3) - spread)
    return mass, centre, inertia


def _text(values: Sequence[float]) -> str:
    return " ".join(repr(float(v)) for v in values)


class Shapes:
    """Collects contact shapes for one MuJoCo model.

    ``prefix`` keeps names apart when two collections end up in the same model.
    """

    def __init__(self, folder: str | Path | None = None, *, gap_m: float | None = None,
                 tolerance_m: float = 1e-4, prefix: str = "") -> None:
        self.folder, self.gap_m, self.tolerance_m = Path(folder or CACHE), gap_m, tolerance_m
        self.prefix = prefix
        self.assets: dict[str, str] = {}
        self.plugins: dict[str, str] = {}
        self.routes: list[dict[str, Any]] = []  # how each geom was made, for reports

    def geom(self, recipe: dict[str, Any], attributes: str = "", name: str = "") -> str:
        """``<geom>`` markup for a recipe; a plain union is felt piece by piece.

        The first piece takes ``name``; the others add a number to it.
        """

        if recipe["op"] == "union":
            return "".join(self.geom(part, attributes, f"{name}_{i}" if name and i else name)
                           for i, part in enumerate(recipe["of"]))
        if name:
            attributes = f'name="{name}" {attributes}'
        native = simple(recipe, self.tolerance_m)
        if native:
            self.routes.append({"route": native["type"], "error_m": native["error_m"]})
            return (f'<geom type="{native["type"]}" size="{_text(native["size"])}" '
                    f'pos="{_text(native["pos"])}" xyaxes="{_text(native["xyaxes"])}" {attributes}/>')
        ready = lay(recipe, self.folder, gap_m=self.gap_m)
        self.routes.append({"route": "equation", **ready})
        tag = self.prefix + ready["name"].replace(".", "_")
        self.plugins[tag] = f'<plugin plugin="{ready["name"]}"><instance name="{tag}"/></plugin>'
        self.assets[tag] = f'<mesh name="{tag}"><plugin instance="{tag}"/></mesh>'
        return f'<geom type="sdf" mesh="{tag}" {attributes}><plugin instance="{tag}"/></geom>'

    def extension(self) -> str:
        return f"<extension>{''.join(self.plugins.values())}</extension>" if self.plugins else ""

    def blocks(self) -> str:
        """Everything the model needs outside ``<worldbody>``, or an empty string."""

        if not self.plugins:
            return ""
        return f"  {self.extension()}\n  {QUIET}\n  <asset>{''.join(self.assets.values())}</asset>\n"


def inertial(recipe: dict[str, Any], *, density: float | None = None,
             mass_kg: float | None = None) -> str:
    """``<inertial>`` markup from the equation, for a given density or total mass."""

    mass, centre, i = mass_of(recipe, density or 1.0)
    if mass_kg is not None:
        mass, i = mass_kg, i * (mass_kg / mass)
    return (f'<inertial pos="{_text(centre)}" mass="{float(mass)!r}" fullinertia="'
            + _text([i[0, 0], i[1, 1], i[2, 2], i[0, 1], i[0, 2], i[1, 2]]) + '"/>')


def world(things: Sequence[dict[str, Any]], folder: str | Path | None = None, *, gap_m: float | None = None,
          tolerance_m: float = 1e-4, floor: bool = True,
          timestep_s: float = 0.002) -> tuple[str, list[dict[str, Any]]]:
    """A MuJoCo world from a list of recipes; returns its XML and how each was made.

    Each thing has a ``name`` and a ``recipe``, and may have ``at`` (metres),
    ``quat``, ``friction`` and ``density`` (kg/m³). Without a density it stays put.
    """

    shapes = Shapes(folder, gap_m=gap_m, tolerance_m=tolerance_m)
    bodies = []
    for thing in things:
        recipe, loose = thing["recipe"], thing.get("density")
        inside = ""
        if loose:
            inside = "<freejoint/>" + inertial(recipe, density=float(loose))
        look = (f'mass="0" condim="4" friction="{float(thing.get("friction", 0.6))!r} 0.005 0.0001"')
        bodies.append(f'<body name="{thing["name"]}" pos="{_text(thing.get("at", (0, 0, 0)))}" '
                      f'quat="{_text(thing.get("quat", (1, 0, 0, 0)))}">{inside}'
                      f"{shapes.geom(recipe, look)}</body>")
    ground = '<geom name="floor" type="plane" size="5 5 .1"/>' if floor else ""
    return (f'<mujoco><option timestep="{timestep_s!r}" integrator="implicitfast" cone="elliptic"/>'
            f"{shapes.blocks()}"
            f"<worldbody>{ground}{''.join(bodies)}</worldbody></mujoco>"), shapes.routes
