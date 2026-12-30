"""The same contact shapes as triangles, for comparison and as a fallback.

Each recipe is turned into a surface mesh, then cut into convex pieces with
CoACD, which is what a triangle-based simulator needs for hollow things. Needs
``scikit-image`` and ``coacd``; neither is used anywhere else.
"""

# ruff: noqa: E501  (MuJoCo markup and code templates read better unbroken)
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

from physical_agent.hardware import implicit as sdf

from .physics import parts_of

FELT = ("table", "cabinet", "drawer", "mug", "ball")


def surface(
    recipe: dict[str, Any], cells: int = 110, finest_m: float = 0.0008
) -> tuple[np.ndarray, np.ndarray]:
    from skimage.measure import marching_cubes

    field = sdf.from_recipe(recipe)
    low, high = np.asarray(field.lower), np.asarray(field.upper)
    step = max(float((high - low).max()) / cells, finest_m)
    # A thin sheet needs cells smaller than itself, or it falls between them.
    step = min(step, max(float((high - low).min()) / 8, finest_m))
    axes = [np.arange(a - 2 * step, b + 2.5 * step, step) for a, b in zip(low, high, strict=True)]
    flat = np.stack(np.meshgrid(axes[1], axes[2], indexing="ij"), -1).reshape(-1, 2)
    values = np.stack(
        [
            field.evaluate(np.column_stack([np.full(len(flat), x), flat])).reshape(
                len(axes[1]), len(axes[2])
            )
            for x in axes[0]
        ]
    ).astype(np.float32)
    points, faces, _, _ = marching_cubes(values, 0.0, spacing=(step,) * 3)
    return points + np.array([a[0] for a in axes]), faces  # wound so each faces outward


def write_stl(path: Path, points: np.ndarray, faces: np.ndarray) -> None:
    corners = points[faces].astype("<f4")
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-20)
    rows = np.zeros(len(faces), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rows["n"], rows["v"] = normal, corners
    path.write_bytes(b"\0" * 80 + struct.pack("<I", len(faces)) + rows.tobytes())


def convex(recipe: dict[str, Any], threshold: float, seed: int) -> tuple[list[Any], int, int]:
    """Convex pieces of one recipe. CoACD can stop its whole process on a mesh
    it dislikes, or fill all memory, so it runs in its own process with limits,
    and is tried again on a coarser mesh."""

    from scipy.spatial import ConvexHull

    points, faces = surface(recipe)
    hull = ConvexHull(points)
    # How deep any of the surface lies below the hull. Volume would not do: a
    # small hole through a table top is a tiny share of it, and must not be filled.
    planes = np.unique(hull.equations.round(9), axis=0)
    deepest = max(
        float(-(points[i : i + 500] @ planes[:, :3].T + planes[:, 3]).max(1).min())
        for i in range(0, len(points), 500)
    )
    if deepest < 0.0005:
        # Already convex but for the mesh's own roughness: one piece, not hundreds.
        tri = hull.simplices.copy()
        n = np.cross(points[tri[:, 1]] - points[tri[:, 0]], points[tri[:, 2]] - points[tri[:, 0]])
        inward = np.einsum("ij,ij->i", n, hull.equations[:, :3]) < 0
        tri[inward] = tri[inward][:, ::-1]
        used, index = np.unique(tri, return_inverse=True)
        return [(points[used], index.reshape(-1, 3))], len(faces), 110

    why = ""
    for cells in (110, 97, 83, 64, 48):
        points, faces = surface(recipe, cells)
        # Exactly lined-up points make CoACD 1.x stop; two millionths of a metre is enough to avoid it.
        points = points + np.random.default_rng(seed).normal(0.0, 2e-6, points.shape)
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder, "a.npz"), Path(folder, "b.npz")
            np.savez(a, p=points, f=faces)
            code = (
                "import resource, sys, numpy as np\nresource.setrlimit(resource.RLIMIT_AS, (8 << 30, 8 << 30))\nsys.path[:] = "
                + repr(sys.path)
                + "\nimport coacd\ncoacd.set_log_level('error')\n"
                f"m = np.load({str(a)!r})\nr = coacd.run_coacd(coacd.Mesh(m['p'], m['f']), threshold={threshold}, seed={seed}, preprocess_mode='off')\n"
                f"np.savez({str(b)!r}, **{{f'{{k}}{{i}}': np.asarray(v) for i, q in enumerate(r) for k, v in zip('pf', q)}})"
            )
            try:
                ran = subprocess.run(
                    [sys.executable, "-c", code],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=300,
                )
            except subprocess.TimeoutExpired:
                why = "took over 300 s"
                continue
            if ran.returncode == 0:
                with np.load(b) as made:
                    return (
                        [(made[f"p{i}"], made[f"f{i}"]) for i in range(len(made) // 2)],
                        len(faces),
                        cells,
                    )
            why = ran.stderr[-300:]
    raise RuntimeError(
        f"CoACD could not cut this shape (threshold {threshold}) at any of the mesh sizes tried: "
        + why
    )


def off_by(
    recipe: dict[str, Any],
    hulls: list[tuple[np.ndarray, np.ndarray]],
    rng: np.random.Generator,
    samples: int = 20000,
) -> dict[str, float]:
    """How far the convex pieces' outer surface is from the recipe, in metres."""

    corners, normals, owner, levels = [], [], [], []
    for i, (p, f) in enumerate(hulls):
        c = p[f].astype(float)
        n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
        keep = np.linalg.norm(n, axis=1) > 1e-14
        c, n = c[keep], n[keep] / np.linalg.norm(n[keep], axis=1, keepdims=True)
        n *= np.sign(np.einsum("ij,ij->i", n, c[:, 0] - p.mean(0)))[:, None]
        corners.append(c)
        normals.append(n)
        owner.append(np.full(len(c), i))
        levels.append(np.einsum("ij,ij->i", n, c[:, 0]))
    points, facing, whose = np.concatenate(corners), np.concatenate(normals), np.concatenate(owner)
    area = np.linalg.norm(
        np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]), axis=1
    )
    chosen = rng.choice(len(points), samples, p=area / area.sum())
    pick = points[chosen]
    a, b = rng.random((2, samples, 1))
    flip = (a + b) > 1
    a, b = np.where(flip, 1 - a, a), np.where(flip, 1 - b, b)
    at = pick[:, 0] + a * (pick[:, 1] - pick[:, 0]) + b * (pick[:, 2] - pick[:, 0])
    # A face whose outside lies in another piece is a cut, not surface: step
    # out a tenth of a millimetre and see whether another piece is there.
    beside = at + 1e-4 * facing[chosen]
    outer = np.ones(samples, bool)
    for j, (n, level) in enumerate(zip(normals, levels, strict=True)):
        others = np.flatnonzero(whose[chosen] != j)
        for i in range(0, len(others), 500):
            part = others[i : i + 500]
            outer[part] &= (beside[part] @ n.T - level).max(1) > 0.0
    away = np.abs(sdf.from_recipe(recipe).evaluate(at[outer]))
    return {
        "mean_m": float(away.mean()),
        "p95_m": float(np.quantile(away, 0.95)),
        "worst_m": float(away.max()),
    }


def build(
    room: dict[str, Any],
    folder: Path,
    *,
    seed: int,
    threshold: float = 0.02,
    names: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Write one STL per convex piece; report time, size and error for each object."""

    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    things = {o["id"]: o for o in room["objects"]}
    names = names or (*FELT, *(n for n in things if n.startswith("robot ")))
    report: dict[str, Any] = {"seed": seed, "threshold": threshold, "objects": {}, "files": {}}
    for name in names:
        files, rows, began = [], [], time.perf_counter()
        for i, recipe in enumerate(parts_of(things[name])):
            cut, before, cells = convex(recipe, threshold, seed)
            for j, (p, f) in enumerate(cut):
                path = folder / f"{name.replace(' ', '_')}_{i}_{j}.stl"
                write_stl(path, p, f)
                files.append(path.name)
            rows.append(
                {
                    "triangles_before": before,
                    "cells": cells,
                    "pieces": len(cut),
                    **off_by(recipe, cut, rng),
                }
            )
        size = sum((folder / f).stat().st_size for f in files)
        report["files"][name] = files
        report["objects"][name] = {
            "seconds": time.perf_counter() - began,
            "pieces": len(files),
            "stl_bytes": size,
            "recipe_bytes": len(json.dumps(parts_of(things[name]), separators=(",", ":"))),
            "p95_m": max(r["p95_m"] for r in rows),
            "worst_m": max(r["worst_m"] for r in rows),
            "sha256": hashlib.sha256(
                b"".join((folder / f).read_bytes() for f in files)
            ).hexdigest(),
            "parts": rows,
        }
    return report
