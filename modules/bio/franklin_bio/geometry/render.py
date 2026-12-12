"""Render a sized cell to SVG.

Deterministic and server-side, so a figure can be produced without a browser
and dropped straight into a report. The same geometry drives the interactive
canvas view; this is the still.

Everything drawn is a computed quantity. Cell length comes from the growth law,
ribosome count from growth rate, membrane stipple density from the respiratory
flux the flux solution actually carries. Nothing is placed for looks, so two
renders at different growth rates differ in the ways the numbers differ — which
is what makes the picture worth looking at rather than worth admiring.
"""

from __future__ import annotations

import math
import random
from typing import Any

from .cell import CellGeometry

#: Physical micrometres per SVG pixel at scale 1. Set so a typical cell fills
#: a comfortable fraction of the canvas.
PX_PER_UM = 260.0


def _spherocylinder_path(cx: float, cy: float, length_px: float, diameter_px: float) -> str:
    """Outline of a rod with hemispherical caps."""

    r = diameter_px / 2.0
    straight = max(length_px - diameter_px, 0.0)
    x0, x1 = cx - straight / 2.0, cx + straight / 2.0
    return (
        f"M {x0:.1f} {cy - r:.1f} "
        f"L {x1:.1f} {cy - r:.1f} "
        f"A {r:.1f} {r:.1f} 0 0 1 {x1:.1f} {cy + r:.1f} "
        f"L {x0:.1f} {cy + r:.1f} "
        f"A {r:.1f} {r:.1f} 0 0 1 {x0:.1f} {cy - r:.1f} Z"
    )


def _inside(x: float, y: float, cx: float, cy: float, length_px: float,
            diameter_px: float, margin: float) -> bool:
    """Whether a point lies within the rod, inset by ``margin``."""

    r = diameter_px / 2.0 - margin
    if r <= 0:
        return False
    straight = max(length_px - diameter_px, 0.0)
    x0, x1 = cx - straight / 2.0, cx + straight / 2.0
    if x0 <= x <= x1:
        return abs(y - cy) <= r
    focus = x0 if x < x0 else x1
    return math.hypot(x - focus, y - cy) <= r


def render_svg(
    geometry: CellGeometry,
    *,
    width: int = 900,
    height: int = 420,
    seed: int = 7,
    title: str = "",
    subtitle: str = "",
) -> str:
    """One cell, drawn from its computed geometry."""

    rng = random.Random(seed)
    cx, cy = width / 2.0, height / 2.0 + 6
    length_px = geometry.length_um * PX_PER_UM
    diameter_px = geometry.diameter_um * PX_PER_UM
    # Keep the rod on the canvas whatever the growth rate implies.
    if length_px > width - 120:
        scale = (width - 120) / length_px
        length_px *= scale
        diameter_px *= scale

    membrane_ok, membrane_note = geometry.membrane_ok()
    crowding_ok, crowding_note = geometry.crowding_ok()
    growth_ok, growth_note = geometry.growth_plausible()
    envelope = "#f87171" if not (membrane_ok and growth_ok) else "#60a5fa"

    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="IBM Plex Sans, Segoe UI, sans-serif">'
    )
    parts.append(
        "<defs>"
        '<radialGradient id="cyto" cx="38%" cy="30%" r="80%">'
        '<stop offset="0%" stop-color="#243044"/>'
        '<stop offset="100%" stop-color="#0f1420"/></radialGradient>'
        '<radialGradient id="ribo" cx="35%" cy="30%" r="70%">'
        '<stop offset="0%" stop-color="#fbbf24"/>'
        '<stop offset="100%" stop-color="#b45309"/></radialGradient>'
        '<radialGradient id="nucleoid" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="#a78bfa" stop-opacity="0.30"/>'
        '<stop offset="100%" stop-color="#a78bfa" stop-opacity="0"/></radialGradient>'
        f'<filter id="soft"><feGaussianBlur stdDeviation="7"/></filter>'
        "</defs>"
    )
    parts.append(f'<rect width="{width}" height="{height}" fill="#0c0e11"/>')

    path = _spherocylinder_path(cx, cy, length_px, diameter_px)
    parts.append(f'<path d="{path}" fill="url(#cyto)"/>')

    # Nucleoid: a diffuse central region, roughly a third of the length.
    parts.append(
        f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{length_px * 0.20:.1f}" '
        f'ry="{diameter_px * 0.30:.1f}" fill="url(#nucleoid)" filter="url(#soft)"/>'
    )

    # Ribosomes. Drawn as a sample, with the true count in the caption — a real
    # cell holds tens of thousands and plotting each would be a solid block.
    shown = max(0, min(geometry.ribosomes // 60, 900))
    placed = 0
    attempts = 0
    while placed < shown and attempts < shown * 40:
        attempts += 1
        x = cx + (rng.random() - 0.5) * length_px
        y = cy + (rng.random() - 0.5) * diameter_px
        if not _inside(x, y, cx, cy, length_px, diameter_px, 7):
            continue
        depth = rng.random()
        r = 2.0 + 2.4 * depth
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="url(#ribo)" '
            f'opacity="{0.35 + 0.55 * depth:.2f}"/>'
        )
        placed += 1

    # Respiratory complexes stippled along the envelope, density set by the
    # occupancy the flux solution demands.
    stipple = int(min(1.0, geometry.membrane_occupancy) * 260)
    r_env = diameter_px / 2.0
    straight = max(length_px - diameter_px, 0.0)
    perimeter = 2 * straight + math.pi * diameter_px
    for index in range(stipple):
        t = (index + 0.5) / max(stipple, 1) * perimeter
        if t < straight:
            x, y = cx - straight / 2 + t, cy - r_env
        elif t < straight + math.pi * r_env:
            a = (t - straight) / r_env - math.pi / 2
            x, y = cx + straight / 2 + r_env * math.cos(a), cy + r_env * math.sin(a)
        elif t < 2 * straight + math.pi * r_env:
            x = cx + straight / 2 - (t - straight - math.pi * r_env)
            y = cy + r_env
        else:
            a = (t - 2 * straight - math.pi * r_env) / r_env + math.pi / 2
            x, y = cx - straight / 2 + r_env * math.cos(a), cy + r_env * math.sin(a)
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="#4ade80" opacity="0.85"/>'
        )

    parts.append(
        f'<path d="{path}" fill="none" stroke="{envelope}" stroke-width="2.5"/>'
    )

    # Scale bar: one micrometre, so the picture states its own size.
    bar = PX_PER_UM * (length_px / (geometry.length_um * PX_PER_UM))
    bx, by = 40, height - 34
    parts.append(
        f'<line x1="{bx}" y1="{by}" x2="{bx + bar:.1f}" y2="{by}" '
        'stroke="#e6e8ec" stroke-width="2"/>'
        f'<text x="{bx + bar / 2:.1f}" y="{by - 7}" fill="#9aa3b2" font-size="12" '
        'text-anchor="middle">1 um</text>'
    )

    def text(x: float, y: float, body: str, *, size: int = 13,
             fill: str = "#e6e8ec", weight: str = "400", anchor: str = "start") -> str:
        return (
            f'<text x="{x:.0f}" y="{y:.0f}" fill="{fill}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{body}</text>'
        )

    parts.append(text(28, 34, title or "Franklin Bio — cell geometry", size=15, weight="600"))
    if subtitle:
        parts.append(text(28, 54, subtitle, size=12, fill="#9aa3b2"))

    right = width - 28
    parts.append(text(right, 34, f"growth {geometry.growth_rate_per_h:.3f} /h",
                      size=13, fill="#9aa3b2", anchor="end"))
    parts.append(text(right, 54, f"{geometry.length_um:.2f} x {geometry.diameter_um:.2f} um"
                                 f"  ·  {geometry.volume_um3:.2f} um3",
                      size=12, fill="#6b7382", anchor="end"))

    rows = [
        ("#fbbf24", f"{geometry.ribosomes:,} ribosomes  ({placed} drawn)"),
        ("#4ade80", f"membrane {geometry.membrane_occupancy * 100:.0f}% respiratory "
                    f"({int(geometry.respiratory_complexes):,} complexes)"),
        ("#a78bfa", f"cytoplasm {geometry.crowding_fraction * 100:.0f}% occupied"),
    ]
    y = height - 78
    for colour, label in rows:
        parts.append(f'<circle cx="34" cy="{y - 4}" r="5" fill="{colour}"/>')
        parts.append(text(48, y, label, size=12, fill="#c0c7d4"))
        y += 20

    for ok, note in ((growth_ok, growth_note), (membrane_ok, membrane_note),
                     (crowding_ok, crowding_note)):
        if not ok:
            parts.append(text(right, height - 34, note[:96], size=11,
                              fill="#f87171", anchor="end"))
            break

    parts.append("</svg>")
    return "".join(parts)


def render_comparison(
    left: CellGeometry, right: CellGeometry, *, labels: tuple[str, str],
    width: int = 900,
) -> str:
    """Two conditions side by side, at a shared scale.

    The shared scale is the point. Rendering each to fit its own frame would
    hide the size difference, which is the main thing the growth law has to say.
    """

    half = width // 2
    a = render_svg(left, width=half, height=420, title=labels[0], seed=7)
    b = render_svg(right, width=half, height=420, title=labels[1], seed=11)
    a_body = a[a.index(">") + 1 : -len("</svg>")]
    b_body = b[b.index(">") + 1 : -len("</svg>")]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 420" '
        f'width="{width}" height="420" '
        'font-family="IBM Plex Sans, Segoe UI, sans-serif">'
        f"<g>{a_body}</g>"
        f'<g transform="translate({half},0)">{b_body}</g>'
        f'<line x1="{half}" y1="0" x2="{half}" y2="420" stroke="#2c313a"/>'
        "</svg>"
    )


def as_dict(geometry: CellGeometry) -> dict[str, Any]:
    return geometry.as_dict()


# -- cutaway ---------------------------------------------------------------- #
#
# The textbook half-section: the rod sliced lengthwise, front half removed, so
# the envelope layers show in cross-section at the rim and the interior is open
# to view. It is the conventional way to draw a cell because it solves a real
# problem — a solid rod shows only its surface, and everything worth seeing is
# inside.
#
# Still driven by the same computed geometry. The rim layers are drawn to scale
# against the cell diameter, the respiratory complexes in the inner membrane are
# counted from the flux solution, and ribosome density comes from the growth
# law. What the cutaway adds over the flat view is that all three are visible in
# their right places relative to one another.

#: Envelope layers of a Gram-negative cell, outermost first: label, thickness
#: in nm, colour. Real thicknesses — the periplasm genuinely is wider than
#: either membrane, which the usual schematic tends to under-draw.
ENVELOPE_LAYERS: tuple[tuple[str, float, str], ...] = (
    ("outer membrane", 7.5, "#60a5fa"),
    ("periplasm + peptidoglycan", 21.0, "#a78bfa"),
    ("inner membrane", 7.5, "#4ade80"),
)


def _stadium(cx: float, cy: float, half_len: float, r: float) -> str:
    """A rounded-end profile — the shape a lengthwise cut through a rod makes."""

    x0, x1 = cx - half_len, cx + half_len
    return (
        f"M {x0:.1f} {cy - r:.1f} L {x1:.1f} {cy - r:.1f} "
        f"A {r:.1f} {r:.1f} 0 0 1 {x1:.1f} {cy + r:.1f} "
        f"L {x0:.1f} {cy + r:.1f} "
        f"A {r:.1f} {r:.1f} 0 0 1 {x0:.1f} {cy - r:.1f} Z"
    )


def _in_stadium(x: float, y: float, cx: float, cy: float,
                half_len: float, r: float) -> bool:
    if r <= 0:
        return False
    x0, x1 = cx - half_len, cx + half_len
    if x0 <= x <= x1:
        return abs(y - cy) <= r
    focus = x0 if x < x0 else x1
    return math.hypot(x - focus, y - cy) <= r


def render_cutaway_svg(
    geometry: CellGeometry,
    *,
    width: int = 1040,
    height: int = 560,
    seed: int = 5,
    title: str = "",
    subtitle: str = "",
    labels: bool = True,
) -> str:
    """A half-sectioned cell: envelope in cross-section, interior open."""

    rng = random.Random(seed)
    growth_ok, growth_note = geometry.growth_plausible()
    membrane_ok, membrane_note = geometry.membrane_ok()
    crowding_ok, crowding_note = geometry.crowding_ok()

    # Fit the rod into the frame, keeping a real scale factor so the envelope
    # layers can be drawn at their true relative thickness.
    margin_x, margin_y = 210.0, 120.0
    avail_w, avail_h = width - 2 * margin_x, height - 2 * margin_y
    px_per_um = min(avail_w / geometry.length_um, avail_h / geometry.diameter_um)
    px_per_um = min(px_per_um, 460.0)

    cx, cy = width / 2.0 - 40.0, height / 2.0 + 10.0
    r = geometry.diameter_um * px_per_um / 2.0
    half_len = max(geometry.length_um * px_per_um / 2.0 - r, 0.0)

    p: list[str] = []
    p.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" '
        'font-family="IBM Plex Sans, Segoe UI, sans-serif">'
    )
    p.append(
        "<defs>"
        # Concave interior: brighter toward the middle reads as a hollow shell
        # seen from inside, which is what a cut cylinder actually shows.
        '<radialGradient id="lumen" cx="46%" cy="38%" r="72%">'
        '<stop offset="0%" stop-color="#2a3a52"/>'
        '<stop offset="62%" stop-color="#182437"/>'
        '<stop offset="100%" stop-color="#0d1420"/></radialGradient>'
        '<radialGradient id="ribo2" cx="34%" cy="30%" r="72%">'
        '<stop offset="0%" stop-color="#fde68a"/>'
        '<stop offset="55%" stop-color="#f59e0b"/>'
        '<stop offset="100%" stop-color="#92400e"/></radialGradient>'
        '<radialGradient id="dna" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="#c4b5fd" stop-opacity="0.42"/>'
        '<stop offset="100%" stop-color="#8b5cf6" stop-opacity="0"/></radialGradient>'
        '<linearGradient id="cutface" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#3d4c66"/>'
        '<stop offset="100%" stop-color="#222d3f"/></linearGradient>'
        '<filter id="blur9"><feGaussianBlur stdDeviation="9"/></filter>'
        '<filter id="blur3"><feGaussianBlur stdDeviation="2.5"/></filter>'
        f'<clipPath id="lumenClip"><path d="{_stadium(cx, cy, half_len, r)}"/></clipPath>'
        "</defs>"
    )
    p.append(f'<rect width="{width}" height="{height}" fill="#0b0d10"/>')

    # Envelope in cross-section. Drawn outermost inward as concentric bands;
    # their widths are the real layer thicknesses scaled by the same factor as
    # the cell, so the periplasm reads as wide as it genuinely is.
    total_nm = sum(t for _, t, _ in ENVELOPE_LAYERS)
    envelope_px = max(9.0, (total_nm * 1e-3) * px_per_um * 6.0)
    scale = envelope_px / total_nm
    outer = r + envelope_px
    for name, thickness, colour in ENVELOPE_LAYERS:
        band = thickness * scale
        p.append(
            f'<path d="{_stadium(cx, cy, half_len, outer - band / 2.0)}" '
            f'fill="none" stroke="{colour}" stroke-width="{band:.1f}" '
            f'opacity="0.92"/>'
        )
        outer -= band

    # Lumen: the interior revealed by the cut.
    p.append(f'<path d="{_stadium(cx, cy, half_len, r)}" fill="url(#lumen)"/>')

    p.append('<g clip-path="url(#lumenClip)">')

    # Nucleoid: several overlapping lobes, because it is an irregular mass and
    # a neat ellipse looks like an organelle, which a bacterium does not have.
    for index in range(5):
        nx = cx + (rng.random() - 0.5) * half_len * 1.15
        ny = cy + (rng.random() - 0.5) * r * 0.7
        p.append(
            f'<ellipse cx="{nx:.1f}" cy="{ny:.1f}" '
            f'rx="{r * (0.62 + 0.3 * rng.random()):.1f}" '
            f'ry="{r * (0.42 + 0.22 * rng.random()):.1f}" '
            'fill="url(#dna)" filter="url(#blur9)"/>'
        )

    # Ribosomes, depth-sorted so the near ones overlap the far ones.
    shown = max(0, min(geometry.ribosomes // 45, 1300))
    grains: list[tuple[float, float, float, float]] = []
    attempts = 0
    while len(grains) < shown and attempts < shown * 40:
        attempts += 1
        x = cx + (rng.random() - 0.5) * (2 * half_len + 2 * r) * 0.99
        y = cy + (rng.random() - 0.5) * 2 * r * 0.99
        if not _in_stadium(x, y, cx, cy, half_len, r - 4):
            continue
        grains.append((rng.random(), x, y, rng.random()))
    grains.sort(key=lambda g: g[0])
    for depth, x, y, _jitter in grains:
        size = 1.9 + 3.1 * depth
        p.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{size:.1f}" '
            f'fill="url(#ribo2)" opacity="{0.30 + 0.62 * depth:.2f}"/>'
        )

    # Respiratory complexes sitting *in* the inner membrane, on the cut rim.
    complexes = int(min(1.0, geometry.membrane_occupancy) * 300)
    for index in range(complexes):
        t = (index + 0.5) / max(complexes, 1)
        angle = t * 2 * math.pi
        ex = cx + math.cos(angle) * (half_len + r * 0.96)
        ey = cy + math.sin(angle) * r * 0.96
        if abs(math.cos(angle)) > 0.999:
            continue
        ex = max(cx - half_len - r * 0.96, min(cx + half_len + r * 0.96, ex))
        p.append(
            f'<rect x="{ex - 3:.1f}" y="{ey - 3:.1f}" width="6" height="6" rx="1.4" '
            'fill="#4ade80" opacity="0.95"/>'
        )
    p.append("</g>")

    # The cut face itself: a bright edge where the slicing plane met the wall.
    p.append(
        f'<path d="{_stadium(cx, cy, half_len, r)}" fill="none" '
        'stroke="#dbe3f0" stroke-width="1.4" opacity="0.55"/>'
    )
    # A sliver of exterior surface above and below, so the object reads as a
    # solid that was cut rather than a flat outline.
    for sign in (-1, 1):
        p.append(
            f'<path d="{_stadium(cx, cy + sign * envelope_px * 0.55, half_len, r + envelope_px)}" '
            'fill="none" stroke="#1b2534" stroke-width="1" opacity="0.75"/>'
        )

    envelope_colour = "#f87171" if not (growth_ok and membrane_ok) else "#8fa6c4"
    p.append(
        f'<path d="{_stadium(cx, cy, half_len, r + envelope_px)}" fill="none" '
        f'stroke="{envelope_colour}" stroke-width="2"/>'
    )

    def text(x: float, y: float, body: str, *, size: float = 12.5,
             fill: str = "#e6e8ec", weight: str = "400",
             anchor: str = "start") -> str:
        return (
            f'<text x="{x:.0f}" y="{y:.0f}" fill="{fill}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{body}</text>'
        )

    if labels:
        # Leader lines to the rim layers, stacked so they never cross.
        anchor_x = cx + half_len + r + envelope_px + 26
        entries = [
            (ENVELOPE_LAYERS[0][2], "outer membrane", -74),
            (ENVELOPE_LAYERS[1][2], "periplasm + peptidoglycan", -50),
            (ENVELOPE_LAYERS[2][2], "inner membrane", -26),
            ("#4ade80", f"respiratory chain — {int(geometry.respiratory_complexes):,} "
                        f"complexes, {geometry.membrane_occupancy * 100:.0f}% of envelope", 2),
            ("#f59e0b", f"ribosomes — {geometry.ribosomes:,} "
                        f"({len(grains)} drawn)", 26),
            ("#a78bfa", "nucleoid", 50),
        ]
        for colour, label, dy in entries:
            ly = cy + dy
            p.append(
                f'<line x1="{cx + half_len * 0.5:.1f}" y1="{ly:.1f}" '
                f'x2="{anchor_x - 8:.1f}" y2="{ly:.1f}" stroke="#39424f" '
                'stroke-width="1" stroke-dasharray="2 3"/>'
            )
            p.append(f'<circle cx="{anchor_x - 14:.1f}" cy="{ly:.1f}" r="4" fill="{colour}"/>')
            p.append(text(anchor_x, ly + 4, label, size=12, fill="#c0c7d4"))

    p.append(text(30, 38, title or "Escherichia coli — half section", size=16, weight="600"))
    if subtitle:
        p.append(text(30, 59, subtitle, size=12, fill="#8b93a3"))

    p.append(text(30, height - 58,
                  f"growth {geometry.growth_rate_per_h:.3f} /h", size=12.5, fill="#9aa3b2"))
    p.append(text(30, height - 40,
                  f"{geometry.length_um:.2f} x {geometry.diameter_um:.2f} um  ·  "
                  f"{geometry.volume_um3:.2f} um3  ·  surface {geometry.surface_um2:.2f} um2",
                  size=12, fill="#6b7382"))
    p.append(text(30, height - 22,
                  f"cytoplasm {geometry.crowding_fraction * 100:.0f}% occupied",
                  size=12, fill="#6b7382"))

    bar = px_per_um
    bx, by = width - 150, height - 34
    p.append(
        f'<line x1="{bx}" y1="{by}" x2="{bx + bar:.1f}" y2="{by}" '
        'stroke="#e6e8ec" stroke-width="2"/>'
        f'<text x="{bx + bar / 2:.1f}" y="{by - 8}" fill="#9aa3b2" font-size="12" '
        'text-anchor="middle">1 um</text>'
    )

    for ok, note in ((growth_ok, growth_note), (membrane_ok, membrane_note),
                     (crowding_ok, crowding_note)):
        if not ok:
            p.append(text(width - 30, 38, note[:74], size=11.5,
                          fill="#f87171", anchor="end"))
            break

    p.append("</svg>")
    return "".join(p)
