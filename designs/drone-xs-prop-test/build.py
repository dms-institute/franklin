"""Drone XS print-test propeller (Gemfan 4023 class, 3 blades, 1.5 mm hub).

PRINT-PIPELINE TEST PART. NOT FOR FLIGHT. An FFF-printed prop on a 3500 KV
motor can shed a blade. Use it to test the Franklin Print loop (CAD -> STL ->
slice -> G-code -> printer), hub fit on the EX1404 shaft, and blade-tip
clearance inside the frame. Fly the bought Gemfan 4023 props.

Run:  .venv/bin/python designs/drone-xs-prop-test/build.py [--ccw]
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cadquery as cq

IN = 25.4
P = {
    "diameter_mm": 4.0 * IN,      # 101.6
    "pitch_mm": 2.3 * IN,         # 58.4
    "blades": 3,
    "shaft_mm": 1.5,
    "shaft_clearance_mm": 0.15,   # FFF holes print undersize; ream to fit
    "hub_od_mm": 7.0,
    "hub_h_mm": 5.5,
    "root_r_mm": 3.2,
    "stations": 9,
}


def chord(r: float, R: float) -> float:
    t = (r - P["root_r_mm"]) / (R - P["root_r_mm"])
    return 7.0 + 4.0 * math.sin(math.pi * min(t * 1.4, 1.0)) * (1 - 0.55 * t) - 2.5 * t ** 3


def thick(r: float, R: float) -> float:
    t = (r - P["root_r_mm"]) / (R - P["root_r_mm"])
    return 2.0 - 1.0 * t          # 2.0 mm root -> 1.0 mm tip (>= 2 perimeters @0.4)


def section(r: float, R: float, hand: int) -> cq.Wire:
    c, th = chord(r, R), thick(r, R)
    beta = math.atan(P["pitch_mm"] / (2 * math.pi * r))
    if r < 6:  # blend into the hub, flatter so the root is solid
        beta *= r / 6
    wire = (cq.Workplane("YZ", origin=(r, 0, P["hub_h_mm"] / 2))
            .ellipse(c / 2, th / 2).wires().val())
    return wire.rotate(cq.Vector(r, 0, P["hub_h_mm"] / 2),
                       cq.Vector(r + 1, 0, P["hub_h_mm"] / 2),
                       hand * math.degrees(beta))


def build(hand: int = 1) -> cq.Workplane:
    R = P["diameter_mm"] / 2
    n = P["stations"]
    radii = [P["root_r_mm"] + (R - 0.6 - P["root_r_mm"]) * i / (n - 1) for i in range(n)]
    blade = cq.Solid.makeLoft([section(r, R, hand) for r in radii], True)
    hub = cq.Workplane("XY").polygon(8, P["hub_od_mm"] / math.cos(math.pi / 8)).extrude(P["hub_h_mm"])
    hub = hub.edges("not |Z").chamfer(0.5)
    prop = hub
    for k in range(P["blades"]):
        prop = prop.union(cq.Workplane().add(blade.rotate(cq.Vector(), cq.Vector(0, 0, 1), 360 * k / P["blades"])))
    bore = P["shaft_mm"] + P["shaft_clearance_mm"]
    return prop.faces(">Z").workplane().hole(bore)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ccw", action="store_true", help="mirror for CCW motors")
    ap.add_argument("--slice", action="store_true", help="slice to MK4IS G-code with PrusaSlicer")
    ap.add_argument("--printer", default="mk4", choices=["mk4", "p1s", "p1s-0.2"])
    ap.add_argument("--material",default="petg", choices=["petg", "pla"])
    ap.add_argument("--out",default=str(Path(__file__).parent / "out"))
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    name = f"drone_xs_prop_4023_{'ccw' if a.ccw else 'cw'}"
    # +1 raises the +Y edge of the +X blade; that edge leads under CCW spin (from above).
    prop = build(1 if a.ccw else -1)
    solid = prop.val()
    assert solid.isValid(), "invalid solid"
    bb = solid.BoundingBox()
    cq.exporters.export(prop, str(out / f"{name}.stl"), tolerance=0.02, angularTolerance=0.1)
    cq.exporters.export(prop, str(out / f"{name}.step"))
    report = {**P, "part": name, "volume_mm3": round(solid.Volume(), 1),
              "mass_g_petg_solid": round(solid.Volume() * 1.27e-3, 2),
              "bbox_mm": [round(bb.xlen, 2), round(bb.ylen, 2), round(bb.zlen, 2)],
              "flight_use": "NO - print-pipeline and fit test only"}
    if a.slice and a.printer.startswith("p1s"):
        from physical_agent.hardware.bambu_profiles import slice_bambu
        report["slice"] = slice_bambu(
            str(out / f"{name}.stl"), "bambu_" + a.printer.replace("-", "_"), a.material,
            output=str(out / "p1s" / f"{name}_{a.printer.upper()}_{a.material.upper()}.gcode.3mf"),
            process_overrides={"enable_support": "1", "support_type": "tree(auto)",
                               "support_on_build_plate_only": "1", "wall_loops": "3",
                               "sparse_infill_density": "100%",
                               "sparse_infill_pattern": "zig-zag",
                               "brim_type": "outer_only", "brim_width": "4"})
    elif a.slice:
        from physical_agent.hardware.gcode import slice_with_external
        report["slice"] = slice_with_external(
            str(out / f"{name}.stl"), "prusa_mk4", material=a.material,
            output=str(out / f"{name}_MK4IS_{a.material.upper()}.gcode"),
            overrides={"fill_density": "100%", "fill_pattern": "rectilinear",
                       "perimeters": "3", "support_material": "1",
                       "support_material_auto": "1",
                       "support_material_buildplate_only": "1", "brim_width": "4"})
    (out / f"{name}.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
