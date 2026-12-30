"""Does the table still hold a person after the hole is cut? Read from the same recipe.

Uses Franklin's solid finite-element check. The table top alone is held where
the four legs meet it; legs, apron and joints are left out. Loads, holding and
material are declared, the result is estimated, and nothing has been broken.
"""

from __future__ import annotations

from typing import Any

from physical_agent.hardware import implicit as sdf
from physical_agent.hardware.fea_solid import solve_solid

from . import room as rooms

MATERIAL = "birch plywood"  # declared; the solid-wood table has no entry of its own
LOAD_N = 800.0


def table_top(holes: list[dict[str, float]], voxel_m: float) -> dict[str, Any]:
    """Press with one person's weight on a 12 cm square beside the usual hole."""

    table = next(o for o in rooms.build(holes)["objects"] if o["id"] == "table")
    top = sdf.from_recipe(next(p["recipe"] for p in table["parts"] if p["id"] == "top"))
    z0, z1 = top.lower[2], top.upper[2]
    corners = [
        {
            "id": f"leg {i}",
            "minimum_m": (min(a, a - s * 0.06), min(b, b - t * 0.06), z0 - 1e-6),
            "maximum_m": (max(a, a - s * 0.06), max(b, b - t * 0.06), z0 + 1e-6),
        }
        for i, (a, b, s, t) in enumerate(
            (s * 0.55, t * 0.30, s, t) for s in (-1, 1) for t in (-1, 1)
        )
    ]
    pressed = {
        "id": "hand",
        "minimum_m": (0.18, -0.11, z1 - voxel_m / 2),
        "maximum_m": (0.30, 0.01, z1 + voxel_m),
    }
    return solve_solid(
        top,
        MATERIAL,
        voxel_m=voxel_m,
        fixed=corners,
        regions=[pressed],
        loads=[{"region": "hand", "force_n": (0.0, 0.0, -LOAD_N)}],
        max_elements=2_000_000,
    )
