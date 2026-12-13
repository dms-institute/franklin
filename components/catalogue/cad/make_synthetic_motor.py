"""Author a synthetic outrunner outline for pipeline verification.

This is **not** vendor CAD and must never be registered as such. T-MOTOR
publishes an overall envelope for the AT3530 (Φ43 x 75 mm) and no model, so
there is nothing to import; this file exists to exercise the CAD attachment
path end to end and to show what the viewport looks like once a real outline is
present.

It is drawn in the *proxy's* frame — mount face at z = -37.5 mm, shaft tip at
+56.2 mm — so the mesh lands where the part's ports already are. A model in its
own frame would render beautifully and mate nowhere.

Registered in ``index.json`` with ``origin: synthetic``, which resolves to
``shape_synthetic`` rather than ``shape_vendor``. The distinction is the whole
point: this is a stand-in for the shape, and the design says so.

    python components/catalogue/cad/make_synthetic_motor.py
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import cadquery as cq

HERE = Path(__file__).resolve().parent
STEP_PATH = HERE / "synthetic_outrunner_3530.step"
INDEX_PATH = HERE / "index.json"

COMPONENT_ID = "brushless_motor_tmotor_at3530_long_shaft"

# Millimetres here; the STEP reader converts. Datums from the proxy frame.
MOUNT_Z = -37.5
SHAFT_TOP_Z = 56.2

BELL_D = 43.0
BASE_D = 41.3
STATOR_D = 35.7
SHAFT_D = 5.0
BOLT_CIRCLE = 19.0
BOLT_D = 3.2
VENT_COUNT = 12


def build() -> cq.Workplane:
    base_h = 10.5
    stator_h = 16.5
    bell_h = 43.5

    base_top = MOUNT_Z + base_h
    stator_top = base_top + stator_h
    bell_bottom = stator_top - 4.0

    # Mounting base with the four-bolt circle a motor is actually held by.
    model = (
        cq.Workplane("XY")
        .workplane(offset=MOUNT_Z)
        .circle(BASE_D / 2.0)
        .extrude(base_h)
        .faces(">Z")
        .workplane()
        .polygon(4, BOLT_CIRCLE, forConstruction=True)
        .vertices()
        .hole(BOLT_D)
    )

    # Stator waist, then the rotating bell over it.
    model = (
        model.faces(">Z")
        .workplane()
        .circle(STATOR_D / 2.0)
        .extrude(stator_h)
    )
    bell = (
        cq.Workplane("XY")
        .workplane(offset=bell_bottom)
        .circle(BELL_D / 2.0)
        .extrude(bell_h)
        .edges(">Z")
        .fillet(3.0)
    )

    # Cooling vents around the bell wall: the feature that reads as a motor
    # rather than a can, and the reason a shape is worth having at all.
    vent_z = bell_bottom + bell_h * 0.42
    for index in range(VENT_COUNT):
        angle = 2.0 * math.pi * index / VENT_COUNT
        cutter = (
            cq.Workplane("XZ")
            .workplane(offset=-BELL_D)
            .center(0.0, vent_z)
            .slot2D(16.0, 5.5, 90)
            .extrude(BELL_D * 2)
            .rotate((0, 0, 0), (0, 0, 1), math.degrees(angle))
        )
        bell = bell.cut(cutter)

    # Vent holes in the bell top face.
    bell = (
        bell.faces(">Z")
        .workplane()
        .polygon(6, 26.0, forConstruction=True)
        .vertices()
        .hole(4.5)
    )

    model = model.union(bell)

    # Shaft, all the way through to the published tip.
    shaft = (
        cq.Workplane("XY")
        .workplane(offset=MOUNT_Z)
        .circle(SHAFT_D / 2.0)
        .extrude(SHAFT_TOP_Z - MOUNT_Z)
    )
    return model.union(shaft)


def main() -> int:
    model = build()
    bounds = model.val().BoundingBox()
    print(
        f"synthetic outrunner  "
        f"{bounds.xlen:.1f} x {bounds.ylen:.1f} x {bounds.zlen:.1f} mm  "
        f"z {bounds.zmin:.1f} .. {bounds.zmax:.1f}"
    )
    cq.exporters.export(model, str(STEP_PATH))
    digest = hashlib.sha256(STEP_PATH.read_bytes()).hexdigest()

    payload = {
        "schema": "franklin.catalogue.cad_index.v1",
        "note": (
            "Provenanced CAD for grounded components. A file present here but "
            "absent from 'entries' is ignored, and a digest mismatch is "
            "refused: geometry without provenance is what the fidelity tags "
            "exist to prevent."
        ),
        "entries": [
            {
                "component_id": COMPONENT_ID,
                "file": STEP_PATH.name,
                "origin": "synthetic",
                "source_url": "",
                "sha256": digest,
                "note": (
                    "Authored by Franklin to verify the CAD attachment path "
                    "and to show a real outline in the viewport. NOT the "
                    "manufacturer's model. T-MOTOR publishes an overall "
                    "envelope for this motor and no CAD; the proportions here "
                    "are a plausible outrunner within that envelope, not a "
                    "measured part. Replace with vendor CAD when available and "
                    "set origin to 'vendor'."
                ),
            }
        ],
    }
    if INDEX_PATH.is_file():
        existing = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        keep = [
            item
            for item in existing.get("entries") or []
            if item.get("component_id") != COMPONENT_ID
        ]
        payload["entries"] = [*keep, *payload["entries"]]
    INDEX_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(f"wrote {STEP_PATH.name} ({STEP_PATH.stat().st_size / 1024:.0f} kB)")
    print(f"wrote {INDEX_PATH.name}  sha256 {digest[:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
