"""Finite-volume arithmetic on a periodic square sheet of cells."""

from __future__ import annotations

import numpy as np


class TissueError(ValueError):
    """A tissue specification that cannot be integrated as written."""


def pattern_field(
    kind: str,
    grid: int,
    *,
    amplitude: float = 1.0,
    high: float = 1.0,
    low: float = 0.0,
    width_cells: float = 2.0,
    radius_cells: float | None = None,
    sigma: float = 1.0,
    seed: int = 0,
) -> np.ndarray:
    """A named ``grid`` x ``grid`` starting pattern.

    ``uniform`` is ``high`` everywhere. ``gradient`` rises left to right from
    ``-amplitude`` to ``+amplitude``. ``ring`` is ``high`` on a Gaussian-edged
    annulus and ``low`` away from it. ``noise`` is normal, from the seed.
    """

    if kind == "uniform":
        return np.full((grid, grid), float(high))
    if kind == "gradient":
        return np.tile(np.linspace(-amplitude, amplitude, grid), (grid, 1))
    if kind == "ring":
        if width_cells <= 0.0:
            raise TissueError("width_cells must be positive")
        radius = grid * 0.28 if radius_cells is None else radius_cells
        offset = np.arange(grid) - (grid - 1) / 2.0
        distance = np.hypot(offset[:, None], offset[None, :])
        return low + (high - low) * np.exp(
            -0.5 * ((distance - radius) / width_cells) ** 2
        )
    if kind == "noise":
        return np.random.default_rng(seed).normal(0.0, sigma, (grid, grid))
    raise TissueError(
        f"unknown pattern {kind!r}; known: gradient, noise, ring, uniform"
    )


def div_grad(conductance: np.ndarray, field: np.ndarray, dx: float) -> np.ndarray:
    """``div(D grad V)``, periodic, with D averaged onto each face.

    Written as a difference of face fluxes, so what leaves one cell enters its
    neighbour and the sheet total is conserved.
    """

    total = np.zeros_like(field, dtype=float)
    for axis in (0, 1):
        face = 0.5 * (conductance + np.roll(conductance, -1, axis))
        flux = face * (np.roll(field, -1, axis) - field)
        total += flux - np.roll(flux, 1, axis)
    return total / (dx * dx)


def gradient_energy(field: np.ndarray, dx: float) -> float:
    """Mean squared gradient over the periodic sheet."""

    return float(
        sum(np.mean((np.roll(field, -1, axis) - field) ** 2) for axis in (0, 1))
        / (dx * dx)
    )


def correlation(a: np.ndarray, b: np.ndarray) -> float:
    """Pearson correlation, and zero when either field is constant."""

    a, b = a - a.mean(), b - b.mean()
    scale = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / scale) if scale > 1e-18 else 0.0
