#!/usr/bin/env python3
"""Regenerate partdata/*.json from published dimension tables.

Expands ISO/DIN fastener and bearing grids, denser cut-length / tooth grids,
and mechanism families (actuators, gearsets, frame stock, connectors, sensors)
so PartSpec rows scale without hand-editing each designation.

Run::

    python3 scripts/generate_partdata.py
    python3 scripts/generate_partdata.py --check

Does not invent vendor SKUs, prices, or URLs. Those belong in
``components/catalogue/``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "physical_agent" / "hardware" / "partdata"
sys.path.insert(0, str(ROOT / "src"))

from physical_agent.hardware.catalogue import (  # noqa: E402
    BUTTON_HEAD_SCREW,
    COIL_SPRING_MM,
    CONNECTOR_SERIES,
    COUNTERSUNK_SCREW,
    CYLINDER_MM,
    ENCODER_ENVELOPES,
    FT_SENSOR_ENVELOPES,
    GEAR_MOTOR_FRAMES,
    HEX_NUT,
    IMU_ENVELOPES,
    NEMA_FRAMES,
    NYLOC_NUT_HEIGHT,
    PLANETARY_RATIOS,
    SERVO_FRAMES,
    SOCKET_HEAD_CAP_SCREW,
    STRAIN_WAVE_SIZES,
    TSLOT_PROFILES,
)

SCREW_LENGTHS_MM = (
    5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 30, 35, 40, 45, 50, 55, 60, 70, 80
)

# PartSpec-only head tables for M10/M12 (ISO 4762 / 7380 / 10642 published).
SOCKET_EXTRA = {
    "M10": {"shank": 0.010, "head_d": 0.0160, "head_h": 0.010, "socket": 0.0080},
    "M12": {"shank": 0.012, "head_d": 0.0180, "head_h": 0.012, "socket": 0.0100},
}
BUTTON_EXTRA = {
    "M10": {"shank": 0.010, "head_d": 0.0175, "head_h": 0.0055, "socket": 0.0060},
    "M12": {"shank": 0.012, "head_d": 0.0210, "head_h": 0.0066, "socket": 0.0080},
}
COUNTERSUNK_EXTRA = {
    "M10": {"shank": 0.010, "head_d": 0.0224, "head_h": 0.0062, "socket": 0.0060},
    "M12": {"shank": 0.012, "head_d": 0.02688, "head_h": 0.00744, "socket": 0.0080},
}

# ISO 7089 / DIN 125 A plain washers (ID, OD, thickness), metres.
WASHERS: dict[str, dict[str, float]] = {
    "M3": {"bore": 0.0032, "outer": 0.007, "width": 0.0005},
    "M4": {"bore": 0.0043, "outer": 0.009, "width": 0.0008},
    "M5": {"bore": 0.0053, "outer": 0.010, "width": 0.0010},
    "M6": {"bore": 0.0064, "outer": 0.012, "width": 0.0016},
    "M8": {"bore": 0.0084, "outer": 0.016, "width": 0.0016},
    "M10": {"bore": 0.0105, "outer": 0.020, "width": 0.0020},
    "M12": {"bore": 0.0130, "outer": 0.024, "width": 0.0025},
}

# Extra hex/nyloc sizes beyond catalogue.SOCKET tables (DIN 934 / DIN 985).
HEX_EXTRA: dict[str, dict[str, float]] = {
    "M10": {"across_flats": 0.0170, "height": 0.0080},
    "M12": {"across_flats": 0.0190, "height": 0.0100},
}
NYLOC_EXTRA: dict[str, float] = {"M10": 0.0100, "M12": 0.0120}

# ISO 15 deep-groove ball bearings: designation → (bore, OD, width) mm.
ISO15_DEEP_GROOVE_MM: dict[str, tuple[float, float, float]] = {
    "623": (3, 10, 4),
    "624": (4, 13, 5),
    "625": (5, 16, 5),
    "626": (6, 19, 6),
    "608": (8, 22, 7),
    "609": (9, 24, 7),
    "6000": (10, 26, 8),
    "6001": (12, 28, 8),
    "6002": (15, 32, 9),
    "6003": (17, 35, 10),
    "6004": (20, 42, 12),
    "6005": (25, 47, 12),
    "6006": (30, 55, 13),
    "6007": (35, 62, 14),
    "6008": (40, 68, 15),
    "6009": (45, 75, 16),
    "6010": (50, 80, 16),
    "6011": (55, 90, 18),
    "6012": (60, 95, 18),
    "6200": (10, 30, 9),
    "6201": (12, 32, 10),
    "6202": (15, 35, 11),
    "6203": (17, 40, 12),
    "6204": (20, 47, 14),
    "6205": (25, 52, 15),
    "6206": (30, 62, 16),
    "6207": (35, 72, 17),
    "6208": (40, 80, 18),
    "6209": (45, 85, 19),
    "6210": (50, 90, 20),
    "6300": (10, 35, 11),
    "6301": (12, 37, 12),
    "6302": (15, 42, 13),
    "6303": (17, 47, 14),
    "6304": (20, 52, 15),
    "6305": (25, 62, 17),
    "6306": (30, 72, 19),
    "6307": (35, 80, 21),
    "6308": (40, 90, 23),
}

EXTRUSION_LENGTHS_MM = tuple(range(50, 1001, 50))
RAIL_LENGTHS_MM = tuple(range(100, 801, 50))
SHAFT_LENGTHS_MM = (50, 75, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700, 800)
TUBE_LENGTHS_MM = (50, 100, 150, 200, 250, 300, 400, 500, 600, 800, 1000)
GEAR_MODULES_MM = (0.5, 0.8, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)
GEAR_TEETH = (10, 12, 14, 15, 16, 18, 20, 24, 25, 30, 36, 40, 48, 50, 60, 72, 80, 100)

# Published NEMA body lengths commonly stocked (mm), not vendor SKUs.
STEPPER_BODY_LENGTHS_MM: dict[str, tuple[int, ...]] = {
    "NEMA11": (28, 32, 45),
    "NEMA14": (28, 34, 42),
    "NEMA17": (34, 40, 48, 60),
    "NEMA23": (56, 76, 104),
    "NEMA34": (80, 98, 150),
}

ROUND_TUBE_MM: dict[str, tuple[float, float]] = {
    "16x1.5": (16.0, 1.5),
    "20x2": (20.0, 2.0),
    "25x2": (25.0, 2.0),
    "30x2": (30.0, 2.0),
    "40x3": (40.0, 3.0),
}
SQUARE_TUBE_MM: dict[str, tuple[float, float]] = {
    "20x2": (20.0, 2.0),
    "25x2": (25.0, 2.0),
    "30x2": (30.0, 2.0),
    "40x3": (40.0, 3.0),
}
ANGLE_MM: dict[str, tuple[float, float]] = {
    "20x20x3": (20.0, 3.0),
    "25x25x3": (25.0, 3.0),
    "30x30x3": (30.0, 3.0),
    "40x40x4": (40.0, 4.0),
}


def _dump(path: Path, parts: list[dict]) -> None:
    """Write one partdata file atomically.

    ``write_text`` truncates before it writes, so a process killed in between
    leaves a zero-byte file. That is not a hypothetical: it happened, and the
    consequence was out of all proportion — ``load_specs`` parses every file in
    this directory, so one empty file took down the entire builder palette, and
    the resulting ``JSONDecodeError`` surfaced through an unrelated broad
    ``except`` as "module_compile: Expecting value: line 1 column 1".

    Writing to a sibling temp file and renaming means the real path only ever
    holds a complete document: ``os.replace`` is atomic within a filesystem, so
    an interrupted run leaves the previous good file untouched.
    """

    payload = json.dumps({"parts": parts}, indent=1, ensure_ascii=True) + "\n"
    temporary = path.with_name(f".{path.name}.partial")
    try:
        temporary.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _screw_row(
    *,
    kind: str,
    standard_name: str,
    size: str,
    length_mm: int,
    head: dict[str, float],
) -> dict:
    length_m = length_mm / 1000.0
    designation = f"{size}x{length_mm}"
    slug = size.lower()
    return {
        "id": f"screw_{kind}_{slug}x{length_mm}",
        "name": f"{standard_name} {size} x {length_mm} mm",
        "designation": designation,
        "standard": f"{standard_name}, {size} x {length_mm} mm",
        "archetype": "stepped_shaft",
        "category": "fastener",
        "material": "stainless A2",
        "colour_hex": "#AEB6BF",
        "dimensions": {
            "steps": [
                {"diameter": head["head_d"], "length": head["head_h"]},
                {"diameter": head["shank"], "length": length_m},
            ],
            "chamfer": 0.0002,
        },
        "procurement": "standard",
        "order_as": f"{standard_name}, {size} x {length_mm} mm",
    }


def generate_fasteners() -> list[dict]:
    parts: list[dict] = []
    socket = {**SOCKET_HEAD_CAP_SCREW, **SOCKET_EXTRA}
    button = {**BUTTON_HEAD_SCREW, **BUTTON_EXTRA}
    countersunk = {**COUNTERSUNK_SCREW, **COUNTERSUNK_EXTRA}
    for size, head in socket.items():
        for length_mm in SCREW_LENGTHS_MM:
            parts.append(
                _screw_row(
                    kind="shcs",
                    standard_name="ISO 4762 socket head cap screw",
                    size=size,
                    length_mm=length_mm,
                    head=head,
                )
            )
    for size, head in button.items():
        for length_mm in SCREW_LENGTHS_MM:
            parts.append(
                _screw_row(
                    kind="bhcs",
                    standard_name="ISO 7380 button head socket screw",
                    size=size,
                    length_mm=length_mm,
                    head=head,
                )
            )
    for size, head in countersunk.items():
        for length_mm in SCREW_LENGTHS_MM:
            parts.append(
                _screw_row(
                    kind="cs",
                    standard_name="ISO 10642 countersunk socket screw",
                    size=size,
                    length_mm=length_mm,
                    head=head,
                )
            )

    hex_sizes = {**HEX_NUT, **HEX_EXTRA}
    nyloc_h = {**NYLOC_NUT_HEIGHT, **NYLOC_EXTRA}
    for size, spec in hex_sizes.items():
        bore = float(size[1:]) / 1000.0
        parts.append(
            {
                "id": f"nut_hex_{size.lower()}",
                "name": f"Hex nut {size}",
                "designation": size,
                "standard": f"DIN 934 hex nut, {size}, "
                f"{spec['across_flats'] * 1000:g} mm A/F",
                "archetype": "polygon_prism",
                "category": "fastener",
                "material": "stainless A2",
                "colour_hex": "#AEB6BF",
                "dimensions": {
                    "across_flats": spec["across_flats"],
                    "height": spec["height"],
                    "bore": bore,
                },
                "procurement": "standard",
                "order_as": f"DIN 934 hex nut, {size}, "
                f"{spec['across_flats'] * 1000:g} mm A/F",
            }
        )
        if size in nyloc_h:
            parts.append(
                {
                    "id": f"nut_nyloc_{size.lower()}",
                    "name": f"Nyloc nut {size}",
                    "designation": size,
                    "standard": f"DIN 985 nyloc nut, {size}",
                    "archetype": "polygon_prism",
                    "category": "fastener",
                    "material": "stainless A2",
                    "colour_hex": "#AEB6BF",
                    "dimensions": {
                        "across_flats": spec["across_flats"],
                        "height": nyloc_h[size],
                        "bore": bore,
                        "nyloc": True,
                    },
                    "procurement": "standard",
                    "order_as": f"DIN 985 nyloc nut, {size}",
                }
            )

    for size, spec in WASHERS.items():
        parts.append(
            {
                "id": f"washer_{size.lower()}",
                "name": f"Flat washer {size}",
                "designation": size,
                "standard": f"ISO 7089 / DIN 125 A plain washer, {size}",
                "archetype": "bored_disc",
                "category": "fastener",
                "material": "stainless A2",
                "colour_hex": "#AEB6BF",
                "dimensions": {
                    "bore": spec["bore"],
                    "outer": spec["outer"],
                    "width": spec["width"],
                },
                "procurement": "standard",
                "order_as": f"ISO 7089 / DIN 125 A plain washer, {size}",
            }
        )

    # Heat-set inserts (published knurl envelopes already in catalogue).
    inserts = {
        "M3": (0.002852, 0.0046, 0.0057),
        "M4": (0.003472, 0.0056, 0.0080),
        "M5": (0.004278, 0.0069, 0.0095),
    }
    for size, (bore, outer, width) in inserts.items():
        parts.append(
            {
                "id": f"insert_{size.lower()}",
                "name": f"Heat-set insert {size}",
                "designation": size,
                "standard": f"knurled brass heat-set insert, {size}",
                "archetype": "bored_disc",
                "category": "fastener",
                "material": "brass",
                "colour_hex": "#C29B45",
                "dimensions": {
                    "bore": bore,
                    "outer": outer,
                    "width": width,
                    "knurl": True,
                },
                "procurement": "standard",
                "order_as": f"knurled brass heat-set insert, {size}",
            }
        )

    # ISO 4029 cup-point set screws and DIN 975 threaded rod (cut to length).
    for size, head in socket.items():
        for length_mm in (5, 6, 8, 10, 12, 16, 20, 25, 30):
            parts.append(
                {
                    "id": f"screw_set_{size.lower()}x{length_mm}",
                    "name": f"Set screw {size} x {length_mm} mm",
                    "designation": f"{size}x{length_mm}",
                    "standard": (
                        f"ISO 4029 cup point set screw, {size} x {length_mm} mm"
                    ),
                    "archetype": "stepped_shaft",
                    "category": "fastener",
                    "material": "stainless A2",
                    "colour_hex": "#AEB6BF",
                    "dimensions": {
                        "steps": [
                            {
                                "diameter": head["shank"],
                                "length": length_mm / 1000.0,
                            }
                        ],
                        "chamfer": 0.0001,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"ISO 4029 cup point set screw, {size} x {length_mm} mm"
                    ),
                }
            )
        for length_mm in (50, 100, 150, 200, 250, 300, 400, 500, 600, 800, 1000):
            parts.append(
                {
                    "id": f"threaded_rod_{size.lower()}_{length_mm}",
                    "name": f"Threaded rod {size} x {length_mm} mm",
                    "designation": f"{size} x {length_mm} mm",
                    "standard": f"DIN 975 threaded rod, {size}, {length_mm} mm",
                    "archetype": "stepped_shaft",
                    "category": "fastener",
                    "material": "stainless A2",
                    "colour_hex": "#AEB6BF",
                    "dimensions": {
                        "steps": [
                            {
                                "diameter": head["shank"],
                                "length": length_mm / 1000.0,
                            }
                        ],
                        "chamfer": 0.0003,
                    },
                    "procurement": "standard",
                    "order_as": f"DIN 975 threaded rod, {size}, {length_mm} mm",
                }
            )
    return parts


def generate_iso15_bearings() -> list[dict]:
    parts: list[dict] = []
    for des, (bore_mm, outer_mm, width_mm) in sorted(ISO15_DEEP_GROOVE_MM.items()):
        bore, outer, width = bore_mm / 1000.0, outer_mm / 1000.0, width_mm / 1000.0
        designation = f"{des}-2RS"
        parts.append(
            {
                "id": f"bearing_{des.lower()}_2rs",
                "name": f"Bearing {designation}",
                "designation": designation,
                "standard": (
                    f"ISO 15 deep-groove ball bearing, "
                    f"{bore_mm:g} x {outer_mm:g} x {width_mm:g} mm"
                ),
                "archetype": "grooved_ring",
                "category": "bearing",
                "material": "bearing steel",
                "colour_hex": "#8D949C",
                "dimensions": {"bore": bore, "outer": outer, "width": width},
                "procurement": "standard",
                "order_as": (
                    f"ISO 15 deep-groove ball bearing, "
                    f"{bore_mm:g} x {outer_mm:g} x {width_mm:g} mm"
                ),
            }
        )
    return parts


def _keep_non_iso15_bearings(existing: list[dict]) -> list[dict]:
    """Preserve taper / thrust / needle / angular / CRB / bushing rows."""

    kept = []
    for row in existing:
        des = str(row.get("designation") or "")
        std = str(row.get("standard") or "")
        if "ISO 15 deep-groove" in std or des.endswith("-2RS") and "deep-groove" in std:
            continue
        if row.get("id", "").startswith("bearing_") and "2rs" in row.get("id", ""):
            # Old deep-groove ids like bearing_625_2rs
            if "deep-groove" in std or "ISO 15" in std:
                continue
        kept.append(row)
    return kept


def generate_structure() -> list[dict]:
    parts: list[dict] = []
    for profile, dims in TSLOT_PROFILES.items():
        for length_mm in EXTRUSION_LENGTHS_MM:
            length_m = length_mm / 1000.0
            row_dims = {
                "section": "tslot",
                "size": dims["size"],
                "slot": dims["slot"],
                "bore": dims["bore"],
                "wall": dims["wall"],
                "length": length_m,
            }
            if "width" in dims:
                # Multi-slot rectangular profiles: keep the short-face T-slot
                # section for mates; record the long-face width for envelopes.
                row_dims["width"] = dims["width"]
            parts.append(
                {
                    "id": f"extrusion_{profile}_{length_mm}",
                    "name": f"{profile} T-slot extrusion, {length_mm} mm",
                    "designation": profile,
                    "standard": (
                        f"{profile} T-slot profile, "
                        f"{dims['slot'] * 1000:g} mm slot, {length_mm} mm"
                    ),
                    "archetype": "extruded_profile",
                    "category": "structure",
                    "material": "6063-T5 aluminium",
                    "colour_hex": "#C3CAD2",
                    "dimensions": row_dims,
                    "procurement": "standard",
                    "order_as": (
                        f"{profile} T-slot profile, "
                        f"{dims['slot'] * 1000:g} mm slot, {length_mm} mm"
                    ),
                }
            )

    for des, (outer_mm, wall_mm) in ROUND_TUBE_MM.items():
        for length_mm in TUBE_LENGTHS_MM:
            parts.append(
                {
                    "id": f"round_tube_{des.replace('x', '_')}_{length_mm}",
                    "name": f"Round tube Ø{des}, {length_mm} mm",
                    "designation": des,
                    "standard": (
                        f"aluminium round tube, {outer_mm:g} mm OD x "
                        f"{wall_mm:g} mm wall, {length_mm} mm"
                    ),
                    "archetype": "extruded_profile",
                    "category": "structure",
                    "material": "6063-T5 aluminium",
                    "colour_hex": "#C3CAD2",
                    "dimensions": {
                        "section": "round_tube",
                        "outer": outer_mm / 1000.0,
                        "wall": wall_mm / 1000.0,
                        "length": length_mm / 1000.0,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"aluminium round tube, {outer_mm:g} mm OD x "
                        f"{wall_mm:g} mm wall, {length_mm} mm"
                    ),
                }
            )

    for des, (size_mm, wall_mm) in SQUARE_TUBE_MM.items():
        for length_mm in TUBE_LENGTHS_MM:
            parts.append(
                {
                    "id": f"square_tube_{des.replace('x', '_')}_{length_mm}",
                    "name": f"Square tube {des}, {length_mm} mm",
                    "designation": des,
                    "standard": (
                        f"aluminium square tube, {size_mm:g} mm x "
                        f"{wall_mm:g} mm wall, {length_mm} mm"
                    ),
                    "archetype": "extruded_profile",
                    "category": "structure",
                    "material": "6063-T5 aluminium",
                    "colour_hex": "#C3CAD2",
                    "dimensions": {
                        "section": "square_tube",
                        "size": size_mm / 1000.0,
                        "wall": wall_mm / 1000.0,
                        "length": length_mm / 1000.0,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"aluminium square tube, {size_mm:g} mm x "
                        f"{wall_mm:g} mm wall, {length_mm} mm"
                    ),
                }
            )

    for des, (leg_mm, wall_mm) in ANGLE_MM.items():
        for length_mm in TUBE_LENGTHS_MM:
            parts.append(
                {
                    "id": f"angle_{des.replace('x', '_')}_{length_mm}",
                    "name": f"Angle {des}, {length_mm} mm",
                    "designation": des,
                    "standard": (
                        f"equal-leg angle, {leg_mm:g} x {leg_mm:g} x "
                        f"{wall_mm:g} mm, {length_mm} mm"
                    ),
                    "archetype": "extruded_profile",
                    "category": "structure",
                    "material": "6063-T5 aluminium",
                    "colour_hex": "#C3CAD2",
                    "dimensions": {
                        "section": "angle",
                        "leg": leg_mm / 1000.0,
                        "wall": wall_mm / 1000.0,
                        "length": length_mm / 1000.0,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"equal-leg angle, {leg_mm:g} x {leg_mm:g} x "
                        f"{wall_mm:g} mm, {length_mm} mm"
                    ),
                }
            )

    # Keep fabricated NEMA mounts from the previous table (procurement=fabricate).
    mounts_path = DATA / "structure.json"
    if mounts_path.is_file():
        old = json.loads(mounts_path.read_text(encoding="utf-8")).get("parts", [])
        for row in old:
            if str(row.get("id", "")).startswith("mount_"):
                parts.append(row)
    return parts


def generate_mechanical_and_profile_stock() -> list[dict]:
    """Coil springs, pneumatic cylinders, structural channel, and I-beam rows.

    Springs derive active coils from the free length and a ``1.25 x wire``
    pitch so coils never interpenetrate. Cylinders use the ISO 6432 / ISO 15552
    bore / rod / stroke / wall grids. Channels and I-beams run the published
    section to the shared cut-length grid used by the other stock.
    """

    parts: list[dict] = []
    for des, (wire_mm, outer_mm, free_mm) in sorted(COIL_SPRING_MM.items()):
        wire, outer, free = wire_mm / 1000.0, outer_mm / 1000.0, free_mm / 1000.0
        pitch = wire * 1.25
        # Two full end turns take up 2 * wire of the free length; the rest is
        # active coils at the nominal pitch. Round down so the packed coil
        # stack never exceeds the stated free length.
        active = max(1, int((free - 2.0 * wire) // pitch))
        parts.append(
            {
                "id": f"spring_{des.replace('x', '_')}",
                "name": f"Compression spring {des.replace('x', ' x ')} mm",
                "designation": des,
                "standard": (
                    f"DIN 2098-series compression spring stock, "
                    f"{wire_mm:g} mm wire, {outer_mm:g} mm OD, {free_mm:g} mm free"
                ),
                "archetype": "coil_spring",
                "category": "hardware",
                "material": "carbon steel",
                "colour_hex": "#AEB6BF",
                "dimensions": {
                    "wire": wire,
                    "outer": outer,
                    "pitch": pitch,
                    "coils": active,
                    "closed_ends": True,
                },
                "procurement": "standard",
                "order_as": (
                    f"compression spring, {wire_mm:g} x {outer_mm:g} x "
                    f"{free_mm:g} mm, closed ends"
                ),
            }
        )

    for des, spec in sorted(CYLINDER_MM.items()):
        bore = float(spec["bore"]) / 1000.0
        rod = float(spec["rod"]) / 1000.0
        stroke = float(spec["stroke"]) / 1000.0
        wall = float(spec["wall"]) / 1000.0
        standard = (
            "ISO 6432 compact" if des.startswith("iso6432")
            else "ISO 15552 tie-rod"
        )
        parts.append(
            {
                "id": f"cylinder_{des}",
                "name": f"Pneumatic cylinder {standard} {des}",
                "designation": des,
                "standard": (
                    f"{standard} pneumatic cylinder, {spec['bore']:g} mm bore, "
                    f"{spec['rod']:g} mm rod, {spec['stroke']:g} mm stroke"
                ),
                "archetype": "cylinder_body",
                "category": "actuation",
                "material": "6061-T6 aluminium",
                "colour_hex": "#B8C0C9",
                "dimensions": {
                    "bore": bore,
                    "wall": wall,
                    "rod": rod,
                    "stroke": stroke,
                },
                "procurement": "standard",
                "order_as": (
                    f"{standard} pneumatic cylinder, {spec['bore']:g} mm bore, "
                    f"{spec['stroke']:g} mm stroke"
                ),
            }
        )

    # Structural channel: 41 x 41 strut channel, 1.6 mm wall.
    for length_mm in TUBE_LENGTHS_MM:
        parts.append(
            {
                "id": f"channel_4141_{length_mm}",
                "name": f"Strut channel 41 x 41, {length_mm} mm",
                "designation": "41x41",
                "standard": (
                    f"41 x 41 mm slotted strut channel, 1.6 mm wall, "
                    f"{length_mm} mm"
                ),
                "archetype": "extruded_profile",
                "category": "structure",
                "material": "carbon steel",
                "colour_hex": "#9AA3AD",
                "dimensions": {
                    "section": "channel",
                    "width": 0.041,
                    "depth": 0.041,
                    "wall": 0.0016,
                    "length": length_mm / 1000.0,
                },
                "procurement": "standard",
                "order_as": (
                    f"41 x 41 mm slotted strut channel, 1.6 mm wall, "
                    f"{length_mm} mm"
                ),
            }
        )

    # Rolled I-beams, IPE de-facto metric series: height, flange width, web,
    # flange thickness.
    IPE_MM: dict[str, tuple[float, float, float, float]] = {
        "ipe100": (100, 55, 4.1, 5.7),
        "ipe120": (120, 64, 4.4, 6.3),
        "ipe140": (140, 73, 4.7, 6.9),
        "ipe160": (160, 82, 5.0, 7.4),
        "ipe180": (180, 91, 5.3, 8.0),
        "ipe200": (200, 100, 5.6, 8.5),
    }
    for des, (height, width, web, flange) in IPE_MM.items():
        for length_mm in TUBE_LENGTHS_MM:
            parts.append(
                {
                    "id": f"i_beam_{des}_{length_mm}",
                    "name": f"I-beam {des.upper()}, {length_mm} mm",
                    "designation": des.upper(),
                    "standard": (
                        f"rolled I-section, {height:g} mm x {width:g} mm, "
                        f"{web:g} mm web x {flange:g} mm flange, {length_mm} mm"
                    ),
                    "archetype": "extruded_profile",
                    "category": "structure",
                    "material": "carbon steel",
                    "colour_hex": "#9AA3AD",
                    "dimensions": {
                        "section": "i_beam",
                        "width": width / 1000.0,
                        "height": height / 1000.0,
                        "web": web / 1000.0,
                        "flange": flange / 1000.0,
                        "length": length_mm / 1000.0,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"rolled I-beam {des.upper()}, {height:g} x {width:g} mm, "
                        f"{length_mm} mm"
                    ),
                }
            )
    return parts


def generate_actuation() -> list[dict]:
    """NEMA / servo / gear-motor / planetary / strain-wave designation grids."""

    parts: list[dict] = []
    for frame, spec in sorted(NEMA_FRAMES.items()):
        size = float(spec["frame"])
        bolt = float(spec["bolt"])
        half = bolt / 2.0
        hole_d = 0.0032 if size < 0.05 else (0.0043 if size < 0.07 else 0.0055)
        for body_mm in STEPPER_BODY_LENGTHS_MM.get(frame, (48,)):
            body_m = body_mm / 1000.0
            parts.append(
                {
                    "id": f"stepper_{frame.lower()}_{body_mm}",
                    "name": f"{frame} stepper, {body_mm} mm body",
                    "designation": f"{frame}-{body_mm}",
                    "standard": (
                        f"{frame} stepper motor frame, {size * 1000:g} mm square, "
                        f"{body_mm} mm body, {bolt * 1000:g} mm bolt square"
                    ),
                    "archetype": "housed_body",
                    "category": "actuation",
                    "material": "electrical steel",
                    "colour_hex": "#2E3439",
                    "dimensions": {
                        "width": size,
                        "depth": size,
                        "height": body_m,
                        "corner": size * 0.08,
                        "hole_diameter": hole_d,
                        "holes": [
                            [-half, -half],
                            [half, -half],
                            [-half, half],
                            [half, half],
                        ],
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"{frame} stepper motor, {body_mm} mm body, "
                        f"{bolt * 1000:g} mm bolt square"
                    ),
                }
            )

    for frame, spec in sorted(SERVO_FRAMES.items()):
        bx, by, bz = (float(v) for v in spec["body"])
        parts.append(
            {
                "id": f"servo_{frame}",
                "name": f"Hobby servo, {frame} size",
                "designation": frame,
                "standard": (
                    f"{frame}-size servo envelope, "
                    f"{float(spec['lug_span']) * 1000:.1f} mm lug span"
                ),
                "archetype": "housed_body",
                "category": "actuation",
                "material": "ABS",
                "colour_hex": "#26292D",
                "dimensions": {
                    "width": bx,
                    "depth": by,
                    "height": bz,
                    "corner": 0.001,
                },
                "procurement": "standard",
                "order_as": (
                    f"{frame}-size hobby servo, "
                    f"{float(spec['lug_span']) * 1000:.1f} mm lug span"
                ),
            }
        )

    for frame, env in sorted(GEAR_MOTOR_FRAMES.items()):
        d = float(env["diameter_m"])
        length = float(env["length_m"])
        parts.append(
            {
                "id": f"gearmotor_{frame}",
                "name": f"DC gear motor {frame}",
                "designation": frame,
                "standard": (
                    f"round-body gearmotor, {d * 1000:g} mm diameter, "
                    f"{length * 1000:g} mm length"
                ),
                "archetype": "housed_body",
                "category": "actuation",
                "material": "carbon steel",
                "colour_hex": "#3B4045",
                "dimensions": {
                    "width": d,
                    "depth": d,
                    "height": length,
                    "corner": d * 0.2,
                },
                "procurement": "standard",
                "order_as": (
                    f"round-body gearmotor, {d * 1000:g} mm diameter, "
                    f"{length * 1000:g} mm length"
                ),
            }
        )

    for frame, motor in sorted(NEMA_FRAMES.items()):
        size = float(motor["frame"])
        for ratio in PLANETARY_RATIOS:
            stages = 1 if ratio <= 10 else (2 if ratio <= 100 else 3)
            body_l = size * 0.55 + stages * size * 0.42
            ratio_tag = str(int(ratio)) if float(ratio).is_integer() else str(ratio)
            parts.append(
                {
                    "id": f"planetary_{frame.lower()}_{ratio_tag.replace('.', 'p')}",
                    "name": f"{frame} planetary {ratio_tag}:1",
                    "designation": f"{frame}-{ratio_tag}",
                    "standard": (
                        f"{frame}-face planetary gearhead, {ratio_tag}:1, "
                        f"{size * 1000:g} mm frame"
                    ),
                    "archetype": "housed_body",
                    "category": "transmission",
                    "material": "6061-T6 aluminium",
                    "colour_hex": "#B8C0C9",
                    "dimensions": {
                        "width": size,
                        "depth": size,
                        "height": body_l,
                        "corner": size * 0.12,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"{frame}-face planetary gearhead, {ratio_tag}:1"
                    ),
                }
            )

    for size_key, spec in sorted(STRAIN_WAVE_SIZES.items()):
        outer = float(spec["outer"])
        width = float(spec["width"])
        for ratio in spec["ratios"]:
            size_slug = size_key.replace("size-", "sz")
            parts.append(
                {
                    "id": f"strain_wave_{size_slug}_{int(ratio)}",
                    "name": f"Strain wave {size_key} {int(ratio)}:1",
                    "designation": f"{size_key}-{int(ratio)}",
                    "standard": (
                        f"strain-wave gearset {size_key}, {int(ratio)}:1, "
                        f"{outer * 1000:g} mm OD"
                    ),
                    "archetype": "housed_body",
                    "category": "transmission",
                    "material": "bearing steel",
                    "colour_hex": "#868E96",
                    "dimensions": {
                        "width": outer,
                        "depth": outer,
                        "height": width,
                        "corner": outer * 0.15,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"strain-wave gearset {size_key}, {int(ratio)}:1"
                    ),
                }
            )
    return parts


def generate_connectors() -> list[dict]:
    """Connector series × gender × published pin grids."""

    parts: list[dict] = []
    for series, meta in sorted(CONNECTOR_SERIES.items()):
        for gender in ("plug", "receptacle"):
            for pin_count in meta["pins"]:
                body_w = 0.012 + 0.002 * int(pin_count)
                parts.append(
                    {
                        "id": f"connector_{series}_{gender}_{int(pin_count)}p",
                        "name": (
                            f"Connector {series} {gender}, {int(pin_count)} pin"
                        ),
                        "designation": f"{series}-{gender}-{int(pin_count)}p",
                        "standard": (
                            f"{series} {gender} connector envelope, "
                            f"{int(pin_count)} pins"
                        ),
                        "archetype": "housed_body",
                        "category": "electrical",
                        "material": "nylon",
                        "colour_hex": "#2B2F33" if gender == "plug" else "#4A5560",
                        "dimensions": {
                            "width": body_w,
                            "depth": 0.010,
                            "height": 0.008,
                            "corner": 0.001,
                        },
                        "procurement": "standard",
                        "order_as": (
                            f"{series} {gender} {int(pin_count)}-pin connector"
                        ),
                    }
                )
    return parts


def generate_sensors() -> list[dict]:
    """Sensor envelope grids; capability stays missing until grounded."""

    parts: list[dict] = [
        {
            "id": "limit_switch_subminiature",
            "name": "Limit switch, subminiature lever",
            "designation": "subminiature",
            "standard": (
                "subminiature basic switch, 12.8 x 6.5 x 5.8 mm, "
                "9.5 mm hole pitch"
            ),
            "archetype": "housed_body",
            "category": "hardware",
            "material": "ABS",
            "colour_hex": "#101317",
            "dimensions": {
                "width": 0.0128,
                "depth": 0.0058,
                "height": 0.0065,
                "corner": 0.0005,
                "hole_diameter": 0.0021,
                "holes": [[-0.00475, 0.0], [0.00475, 0.0]],
            },
            "procurement": "select",
            "order_as": "",
            "notes": "capability_status=missing until trip_pose declared",
        }
    ]
    for key, env in sorted(ENCODER_ENVELOPES.items()):
        d = float(env["diameter_m"])
        t = float(env["thickness_m"])
        parts.append(
            {
                "id": f"encoder_{key}",
                "name": f"Rotary encoder {key}",
                "designation": key,
                "standard": (
                    f"encoder envelope Ø{d * 1000:g} x {t * 1000:g} mm"
                ),
                "archetype": "housed_body",
                "category": "hardware",
                "material": "ABS",
                "colour_hex": "#2A2E33",
                "dimensions": {
                    "width": d,
                    "depth": d,
                    "height": t,
                    "corner": d * 0.2,
                },
                "procurement": "select",
                "order_as": "",
                "notes": "capability_status=missing; geometry only",
            }
        )
    for key, env in sorted(IMU_ENVELOPES.items()):
        w, d, h = float(env["width_m"]), float(env["depth_m"]), float(env["height_m"])
        parts.append(
            {
                "id": f"imu_{key.replace('x', '_')}",
                "name": f"IMU module {key}",
                "designation": key,
                "standard": (
                    f"IMU envelope {w * 1000:g}x{d * 1000:g}x{h * 1000:g} mm"
                ),
                "archetype": "housed_body",
                "category": "hardware",
                "material": "ABS",
                "colour_hex": "#1B5E20",
                "dimensions": {
                    "width": w,
                    "depth": d,
                    "height": h,
                    "corner": 0.0008,
                },
                "procurement": "select",
                "order_as": "",
                "notes": "capability_status=missing; geometry only",
            }
        )
    for key, env in sorted(FT_SENSOR_ENVELOPES.items()):
        d = float(env["diameter_m"])
        h = float(env["height_m"])
        parts.append(
            {
                "id": f"ft_sensor_{key}",
                "name": f"Force-torque sensor {key}",
                "designation": key,
                "standard": (
                    f"F-T envelope Ø{d * 1000:g} x {h * 1000:g} mm"
                ),
                "archetype": "housed_body",
                "category": "hardware",
                "material": "6061-T6 aluminium",
                "colour_hex": "#455A64",
                "dimensions": {
                    "width": d,
                    "depth": d,
                    "height": h,
                    "corner": d * 0.15,
                },
                "procurement": "select",
                "order_as": "",
                "notes": "capability_status=missing; calibration matrix missing",
            }
        )
    return parts


def generate_linear_motion() -> list[dict]:
    parts: list[dict] = []
    bushings = {
        "LM6UU": (0.006, 0.012, 0.019),
        "LM8UU": (0.008, 0.015, 0.024),
        "LM10UU": (0.010, 0.019, 0.029),
        "LM12UU": (0.012, 0.021, 0.030),
        "LM16UU": (0.016, 0.028, 0.037),
        "LM20UU": (0.020, 0.032, 0.042),
        "LM25UU": (0.025, 0.040, 0.058),
    }
    for des, (bore, outer, width) in bushings.items():
        parts.append(
            {
                "id": f"linear_bushing_{des.lower()}",
                "name": f"Linear ball bushing {des}",
                "designation": des,
                "standard": f"{des} linear ball bushing, {bore * 1000:g} mm shaft",
                "archetype": "bored_disc",
                "category": "linear_motion",
                "material": "bearing steel",
                "colour_hex": "#8D949C",
                "dimensions": {
                    "bore": bore,
                    "outer": outer,
                    "width": width,
                    "chamfer": 0.0004,
                },
                "procurement": "standard",
                "order_as": f"{des} linear ball bushing, {bore * 1000:g} mm shaft",
            }
        )

    rails = {
        "MGN9": (0.009, 0.0065),
        "MGN12": (0.012, 0.008),
        "MGN15": (0.015, 0.010),
    }
    for series, (w, h) in rails.items():
        for length_mm in RAIL_LENGTHS_MM:
            parts.append(
                {
                    "id": f"rail_{series.lower()}_{length_mm}",
                    "name": f"{series} linear rail, {length_mm} mm",
                    "designation": series,
                    "standard": (
                        f"{series} profile rail, {w * 1000:g} x {h * 1000:g} mm, "
                        f"{length_mm} mm"
                    ),
                    "archetype": "extruded_profile",
                    "category": "linear_motion",
                    "material": "bearing steel",
                    "colour_hex": "#8D949C",
                    "dimensions": {
                        "section": "rectangle",
                        "width": w,
                        "height": h,
                        "length": length_mm / 1000.0,
                        "corner": 0.0006,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"{series} profile rail, {w * 1000:g} x {h * 1000:g} mm, "
                        f"{length_mm} mm"
                    ),
                }
            )

    for dia_mm in (6, 8, 10, 12, 16, 20):
        for length_mm in SHAFT_LENGTHS_MM:
            parts.append(
                {
                    "id": f"linear_shaft_d{dia_mm}_{length_mm}",
                    "name": f"Linear shaft Ø{dia_mm} x {length_mm} mm",
                    "designation": f"Ø{dia_mm} h6",
                    "standard": (
                        f"precision linear shaft, {dia_mm} mm h6, {length_mm} mm"
                    ),
                    "archetype": "stepped_shaft",
                    "category": "linear_motion",
                    "material": "bearing steel",
                    "colour_hex": "#8D949C",
                    "dimensions": {
                        "steps": [
                            {
                                "diameter": dia_mm / 1000.0,
                                "length": length_mm / 1000.0,
                            }
                        ],
                        "chamfer": 0.0005,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"precision linear shaft, {dia_mm} mm h6, {length_mm} mm"
                    ),
                }
            )

    # Preserve SFU ball-screw / nut / carriage rows from the prior file.
    old_path = DATA / "linear_motion.json"
    if old_path.is_file():
        old = json.loads(old_path.read_text(encoding="utf-8")).get("parts", [])
        for row in old:
            rid = str(row.get("id", ""))
            if rid.startswith(("ballscrew_", "ballnut_", "carriage_")):
                parts.append(row)
    return parts


def generate_transmission() -> list[dict]:
    parts: list[dict] = []
    for module_mm in GEAR_MODULES_MM:
        module = module_mm / 1000.0
        for teeth in GEAR_TEETH:
            pd_mm = module_mm * teeth
            bore = 0.005 if module_mm <= 1.0 else (0.008 if module_mm < 2 else 0.010)
            face = 0.008 if module_mm <= 1.0 else 0.012
            hub_outer = max(bore * 2.2, pd_mm / 1000.0 * 0.45)
            parts.append(
                {
                    "id": f"gear_m{module_mm:g}_z{teeth}".replace(".", "p"),
                    "name": f"Spur gear m{module_mm:g} z{teeth}",
                    "designation": f"m{module_mm:g} z{teeth}",
                    "standard": (
                        f"ISO 53 spur gear, module {module_mm:g} mm, {teeth} teeth, "
                        f"{pd_mm:.1f} mm pitch diameter"
                    ),
                    "archetype": "toothed_wheel",
                    "category": "transmission",
                    "material": "POM acetal",
                    "colour_hex": "#9FA7B0",
                    "dimensions": {
                        "tooth_form": "involute",
                        "module": module,
                        "teeth": teeth,
                        "bore": bore,
                        "face": face,
                        "hub_outer": hub_outer,
                        "hub_length": face + 0.005,
                    },
                    "procurement": "standard",
                    "order_as": (
                        f"ISO 53 spur gear, module {module_mm:g} mm, {teeth} teeth, "
                        f"{pd_mm:.1f} mm pitch diameter"
                    ),
                }
            )

    # Preserve pulleys / sprockets / belts from prior transmission.json.
    old_path = DATA / "transmission.json"
    if old_path.is_file():
        old = json.loads(old_path.read_text(encoding="utf-8")).get("parts", [])
        for row in old:
            rid = str(row.get("id", ""))
            if rid.startswith(("pulley_", "sprocket_", "belt_")):
                parts.append(row)
    return parts


def write_all() -> dict[str, int]:
    fastener = generate_fasteners()
    existing_bearing = []
    bearing_path = DATA / "bearing.json"
    if bearing_path.is_file():
        existing_bearing = json.loads(
            bearing_path.read_text(encoding="utf-8")
        ).get("parts", [])
    bearing = generate_iso15_bearings() + _keep_non_iso15_bearings(existing_bearing)
    structure = generate_structure()
    linear = generate_linear_motion()
    transmission = generate_transmission()
    actuation = generate_actuation()
    connectors = generate_connectors()
    sensors = generate_sensors()
    mechanism_stock = generate_mechanical_and_profile_stock()

    _dump(DATA / "fastener.json", fastener)
    _dump(DATA / "bearing.json", bearing)
    _dump(DATA / "structure.json", structure)
    _dump(DATA / "linear_motion.json", linear)
    _dump(DATA / "transmission.json", transmission)
    _dump(DATA / "actuation.json", actuation)
    _dump(DATA / "connectors.json", connectors)
    _dump(DATA / "sensors.json", sensors)
    _dump(DATA / "mechanical.json", mechanism_stock)

    # housings.json + hardware.json are hand-authored envelopes — leave them.
    total = (
        len(fastener)
        + len(bearing)
        + len(structure)
        + len(linear)
        + len(transmission)
        + len(actuation)
        + len(connectors)
        + len(sensors)
        + len(mechanism_stock)
    )
    # Count hand files too for pack.json.
    for name in ("housings.json", "hardware.json"):
        path = DATA / name
        if path.is_file():
            total += len(json.loads(path.read_text(encoding="utf-8")).get("parts", []))

    pack = {
        "id": "standard_mechanical",
        "name": "Standard mechanical families",
        "description": (
            "Fasteners, bearings, T-slot / tube / angle stock, transmission, "
            "linear motion, actuation, connectors, sensors, and housings, "
            "generated from published dimension tables. Families and geometry "
            "only: grounding to verified manufacturer designations is a "
            "separate layer (components/catalogue)."
        ),
        "covers": [],
        "part_count": total,
        "source": "published dimension tables and standards "
        "(scripts/generate_partdata.py)",
    }
    (DATA / "pack.json").write_text(
        json.dumps(pack, indent=1, ensure_ascii=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "fastener": len(fastener),
        "bearing": len(bearing),
        "structure": len(structure),
        "linear_motion": len(linear),
        "transmission": len(transmission),
        "actuation": len(actuation),
        "connectors": len(connectors),
        "sensors": len(sensors),
        "mechanical": len(mechanism_stock),
        "total_with_hand": total,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="regenerate twice and fail unless output is byte-identical",
    )
    args = parser.parse_args()
    if args.check:
        counts = write_all()
        after1 = {p.name: p.read_bytes() for p in sorted(DATA.glob("*.json"))}
        counts2 = write_all()
        after2 = {p.name: p.read_bytes() for p in sorted(DATA.glob("*.json"))}
        if counts != counts2 or after1 != after2:
            changed = sorted(
                name for name in after1 if after1.get(name) != after2.get(name)
            )
            print(
                json.dumps(
                    {
                        "ok": False,
                        "counts": counts,
                        "counts2": counts2,
                        "changed": changed,
                    },
                    indent=2,
                )
            )
            return 1
        print(json.dumps({"ok": True, "counts": counts}, indent=2))
        return 0

    counts = write_all()
    print(json.dumps(counts, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
