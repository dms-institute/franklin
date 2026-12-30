"""Turn a scanned surface into a recipe: a simple base shape, then waves for what is left.

The wave terms are picked one at a time, each being the one that explains most
of what is still wrong, and the heights of all of them are solved again after
every pick. Two plain alternatives with the same number of stored numbers are
fitted beside it, so a report can say whether waves were worth using.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from physical_agent.hardware import implicit as sdf

NUMBERS_PER_TERM = 5
Model = Callable[[np.ndarray], np.ndarray]


def samples(
    points: np.ndarray, faces: np.ndarray, count: int, rng: np.random.Generator
) -> np.ndarray:
    """Evenly spread random points on a triangle surface."""

    corner = points[faces]
    area = np.linalg.norm(
        np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0]), axis=1
    )
    pick = corner[rng.choice(len(corner), count, p=area / area.sum())]
    a, b = rng.random((2, count, 1))
    flip = a + b > 1
    a, b = np.where(flip, 1 - a, a), np.where(flip, 1 - b, b)
    return pick[:, 0] + a * (pick[:, 1] - pick[:, 0]) + b * (pick[:, 2] - pick[:, 0])


def base(at: np.ndarray) -> dict[str, Any]:
    """The rounded block (superquadric) that lies closest to the points."""

    from scipy.optimize import least_squares

    low, high = at.min(0), at.max(0)
    size = high - low

    def recipe(v: np.ndarray) -> dict[str, Any]:
        return sdf.translate(
            sdf.superquadric(tuple(size * np.exp(v[:3])), float(v[3]), float(v[4])),
            tuple((low + high) / 2 + size * v[5:]),
        ).recipe

    def wrong(v: np.ndarray) -> np.ndarray:
        return sdf.from_recipe(recipe(v)).evaluate(at) / size.max()

    found = least_squares(
        wrong,
        [0, 0, 0, 0.9, 0.9, 0, 0, 0],
        loss="soft_l1",
        f_scale=0.01,
        bounds=([-0.3] * 3 + [0.2, 0.2] + [-0.15] * 3, [0.3] * 3 + [1.9, 1.9] + [0.15] * 3),
    )
    return recipe(found.x)


def _greedy(
    at: np.ndarray,
    left: np.ndarray,
    count: int,
    tries: int,
    propose: Callable[[int], np.ndarray],
    columns: Callable[[np.ndarray], np.ndarray],
    ridge: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Pick shapes one by one from random proposals; solve all heights after each."""

    chosen: list[np.ndarray] = []
    table = np.zeros((len(at), 0))
    now, heights = left.copy(), np.zeros(0)
    for _ in range(count):
        options = propose(tries)
        best = (-1.0, None, None)
        for option in options:
            c = columns(option)
            q, r = np.linalg.qr(c)
            if abs(r[-1, -1]) < 1e-9 * max(abs(r[0, 0]), 1e-30):
                continue
            gain = float(((q.T @ now) ** 2).sum())
            if gain > best[0]:
                best = (gain, option, c)
        chosen.append(best[1])
        table = np.hstack([table, best[2]])
        gram = table.T @ table + ridge * len(at) * np.eye(table.shape[1])
        heights = np.linalg.solve(gram, table.T @ left)
        now = left - table @ heights
    return np.array(chosen), heights


def waves(
    at: np.ndarray,
    left: np.ndarray,
    count: int,
    rng: np.random.Generator,
    *,
    shortest_m: float,
    tries: int = 300,
) -> list[list[float]]:
    """``count`` terms ``[height, kx, ky, kz, phase]``, ready for the ``waves`` operation."""

    longest = 2.5 * float(np.ptp(at, axis=0).max())

    def propose(n: int) -> np.ndarray:
        way = rng.normal(size=(n, 3))
        length = np.exp(rng.uniform(np.log(shortest_m), np.log(longest), n))
        return way / np.linalg.norm(way, axis=1, keepdims=True) * (2 * np.pi / length)[:, None]

    def columns(k: np.ndarray) -> np.ndarray:
        turn = at @ k
        return np.column_stack([np.sin(turn), np.cos(turn)])

    k, h = _greedy(at, left, count, tries, propose, columns, 1e-4)
    a, b = h[::2], h[1::2]
    return np.column_stack([np.hypot(a, b), k, np.arctan2(b, a)]).tolist()


def bumps(
    at: np.ndarray,
    left: np.ndarray,
    count: int,
    rng: np.random.Generator,
    *,
    shortest_m: float,
    tries: int = 300,
) -> Model:
    """The first alternative: round bumps, also five numbers each (centre, width, height)."""

    longest = float(np.ptp(at, axis=0).max())

    def propose(n: int) -> np.ndarray:
        width = np.exp(rng.uniform(np.log(shortest_m / 2), np.log(longest), n))
        return np.column_stack([at[rng.integers(len(at), size=n)], width])

    def column(o: np.ndarray, p: np.ndarray) -> np.ndarray:
        return np.exp(-((p - o[:3]) ** 2).sum(1) / (2 * o[3] ** 2))[:, None]

    chosen, h = _greedy(at, left, count, tries, propose, lambda o: column(o, at), 1e-4)
    return lambda p: np.hstack([column(o, p) for o in chosen]) @ h


def grid(at: np.ndarray, left: np.ndarray, numbers: int) -> Model:
    """The second alternative: a table of heights by direction, blended between entries."""

    middle = (at.min(0) + at.max(0)) / 2
    rows = max(2, round((numbers / 2) ** 0.5))
    around = max(3, numbers // rows)

    def table(p: np.ndarray) -> np.ndarray:
        d = p - middle
        d = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)
        u = (np.arctan2(d[:, 1], d[:, 0]) / (2 * np.pi) % 1.0) * around
        v = np.arccos(np.clip(d[:, 2], -1, 1)) / np.pi * (rows - 1)
        i, j = np.floor(u).astype(int), np.minimum(np.floor(v).astype(int), rows - 2)
        fu, fv = u - i, v - j
        out = np.zeros((len(p), rows * around))
        row = np.arange(len(p))
        for di, dj, w in (
            (0, 0, (1 - fu) * (1 - fv)),
            (1, 0, fu * (1 - fv)),
            (0, 1, (1 - fu) * fv),
            (1, 1, fu * fv),
        ):
            out[row, (j + dj) * around + (i + di) % around] += w
        return out

    t = table(at)
    h = np.linalg.solve(t.T @ t + 1e-4 * len(at) / t.shape[1] * np.eye(t.shape[1]), t.T @ left)
    return lambda p: table(p) @ h


def away(value: Model, at: np.ndarray, step: float = 1e-5) -> np.ndarray:
    """Distance from each point to the surface where ``value`` is zero, to first order."""

    slope = np.column_stack(
        [(value(at + e) - value(at - e)) / (2 * step) for e in np.eye(3) * step]
    )
    return np.abs(value(at)) / np.maximum(np.linalg.norm(slope, axis=1), 0.2)


def compare(
    points: np.ndarray,
    faces: np.ndarray,
    *,
    seed: int,
    counts: Sequence[int] = (0, 4, 8, 16, 32, 64),
    fitted_on: int = 4000,
    tested_on: int = 3000,
) -> dict[str, Any]:
    """Error against the number of terms, on points that were not used in the fit."""

    rng = np.random.default_rng(seed)
    at, test = samples(points, faces, fitted_on, rng), samples(points, faces, tested_on, rng)
    start = base(at)
    field = sdf.from_recipe(start)
    left, size = field.evaluate(at), float(np.ptp(points, axis=0).max())
    shortest = size / 12
    rows, recipes = [], {}

    def error(extra: Model | None) -> dict[str, float]:
        e = away(field.evaluate if extra is None else lambda p: field.evaluate(p) - extra(p), test)
        return {"mean_m": float(e.mean()), "p95_m": float(np.quantile(e, 0.95))}

    for n in counts:
        if n == 0:
            rows.append({"terms": 0, "numbers": 0, "base only": error(None)})
            continue
        terms = waves(at, left, n, np.random.default_rng([seed, n, 1]), shortest_m=shortest)
        recipes[n] = {"op": "waves", "of": start, "terms": terms}
        made = sdf.from_recipe(recipes[n]).evaluate
        rows.append(
            {
                "terms": n,
                "numbers": n * NUMBERS_PER_TERM,
                "waves": error(lambda p, made=made: field.evaluate(p) - made(p)),
                "bumps": error(
                    bumps(at, left, n, np.random.default_rng([seed, n, 2]), shortest_m=shortest)
                ),
                "grid": error(grid(at, left, n * NUMBERS_PER_TERM)),
            }
        )
    return {
        "seed": seed,
        "size_m": size,
        "fitted_on": fitted_on,
        "tested_on": tested_on,
        "shortest_wave_m": shortest,
        "base": start,
        "rows": rows,
        "recipes": recipes,
    }
