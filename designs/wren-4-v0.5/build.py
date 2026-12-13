"""Wren 4 v0.5.1 editable Franklin dry-fit model. Source dimensions in mm."""
import hashlib
import json
import math
import sys
from pathlib import Path

from physical_agent.adapters.cad import CadQueryAdapter
from physical_agent.hardware.assembly import Assembly
from physical_agent.hardware.device_package import export_device_package, validate_device_package
from physical_agent.hardware.plates import PlateSpec, HoleSpec, build_custom_plate, resolve_holes
from physical_agent.hardware.solids import Transform
from physical_agent.harness_gate import get_and_acknowledge

ROOT = Path(__file__).resolve().parent
ANGLES = [45, 135, 225, 315]
ROOTS = [28, 37]
PROP = 101.6
TRAY_WIDTH = 30
TRAY_LENGTH = 44
TRAY_CENTER = 48
FOOTPRINTS = {"GPS": (25,25), "camera": (19.6,14)}


def xy(r, a):
    return (r * math.cos(math.radians(a)), r * math.sin(math.radians(a)))


def layout(r):
    # Nearest disk edge to a 30 mm wide accessory rail on the longitudinal axis.
    return dict(radius_mm=r, adjacent_gap_mm=r * math.sqrt(2) - PROP,
                hub_gap_mm=math.hypot(r/math.sqrt(2)-38, r/math.sqrt(2)-33) - PROP/2,
                rail_gap_mm=r / math.sqrt(2) - TRAY_WIDTH/2 - PROP / 2)


def plate(name, w, h, t, holes):
    return PlateSpec(part_id=name, material="PETG", width_m=w/1000, depth_m=h/1000,
                     thickness_m=t/1000, fastener="M3", pattern="custom",
                     custom_holes=[HoleSpec(id=f"h{i}", x_m=x/1000, y_m=y/1000,
                                           diameter_m=d/1000) for i, (x,y,d) in enumerate(holes)])


def specifications(r):
    mount = [(*xy(d,a), 3.3) for a in ANGLES for d in ROOTS]
    fc = [(x,y,3.3) for x in (-12.75,12.75) for y in (-12.75,12.75)]
    tray = [(x,y,3.3) for x in (-32,32) for y in (-7,7)]
    yield plate("hub", 76, 66, 3, mount+fc+tray), [(0,0,1.5,0)]
    length = r + 11 - 22
    c = 22 + length/2
    holes = [(d-c,0,3.3) for d in ROOTS] + [(r-c,0,6)]
    holes += [(r-c+x,y,2.3) for x in (-4.5,4.5) for y in (-4.5,4.5)]
    yield plate("arm",length,20,6,holes), [(*xy(c,a),-3,a) for a in ANGLES]
    yield plate("tray",TRAY_LENGTH,TRAY_WIDTH,2, [(-16,y,3.3) for y in (-7,7)] +
                [(x,y,3) for x in (0,13) for y in (-8,8)]), [(TRAY_CENTER,0,4,0),(-TRAY_CENTER,0,4,180)]


class PlateCAD(CadQueryAdapter):
    """Build the actual bores from Franklin hole ports, independently check net volume."""
    def build(self, spec, out):
        cq = self._load()
        dims = [v*1000 for v in (spec.width_m,spec.depth_m,spec.thickness_m)]
        body = cq.Workplane("XY").box(*dims)
        expected = math.prod(dims)
        for hole in resolve_holes(spec):
            x,y,rad = hole.x_m*1000,hole.y_m*1000,hole.diameter_m*500
            body = body.cut(cq.Workplane("XY").center(x,y).circle(rad).extrude(dims[2],both=True))
            expected -= math.pi*rad**2*dims[2]
        shape = body.val()
        if not shape.isValid() or not math.isclose(shape.Volume(),expected,rel_tol=1e-6):
            raise ValueError(f"Invalid or overlapping holes on {spec.part_id}")
        path = out / spec.part_id
        shape.exportStep(str(path.with_suffix(".step")))
        shape.exportStl(str(path.with_suffix(".stl")), tolerance=0.02,angularTolerance=0.1)
        return shape

    def assembly_step(self, solids, out):
        cq = self._load()
        for i, left in enumerate(solids):
            for right in solids[i+1:]:
                if left.intersect(right).Volume() > 1e-5:
                    raise ValueError("Frame interference")
        cq.Compound.makeCompound(solids).exportStep(str(out/"frame.step"))


def main(out):
    get_and_acknowledge()
    out.mkdir(parents=True,exist_ok=False)
    trials = [layout(r) for r in (80,88,94,100,104,108)]
    chosen = next(t for t in trials if t["hub_gap_mm"] >= 3 and t["rail_gap_mm"] >= 3 and t["adjacent_gap_mm"] >= 10)
    asm = Assembly(id="wren4_fit",name="Wren 4 v0.5 fit prototype")
    cad = PlateCAD()
    solids = []
    for spec, poses in specifications(chosen["radius_mm"]):
        part = build_custom_plate(spec)
        shape = cad.build(spec,out)
        for i,(x,y,z,a) in enumerate(poses):
            pose = Transform(position_m=(x/1000,y/1000,z/1000),
                             rotation_euler_xyz_rad=(0,0,math.radians(a)))
            asm.add(f"{spec.part_id}_{i}",part,world_transform=pose)
            solids.append(shape.rotate((0,0,0),(0,0,1),a).translate((x,y,z)))
    cad.assembly_step(solids,out)
    margins = {}
    for component,(length,width) in FOOTPRINTS.items():
        # Reserve the inner 14 mm for the deck and the fasteners.
        margin = min((TRAY_LENGTH-14-length)/2, (TRAY_WIDTH-width)/2)
        if margin < 2:
            raise ValueError(f"{component} footprint lacks edge clearance")
        margins[component] = margin
    checks = dict(tray_footprint_margin_mm=margins, trials=trials,selected=chosen,printed_solids=len(solids),
                  nominal_solid_cm3=sum(s.Volume() for s in solids)/1000,
                  physical_validation=False,flight_ready=False,electronics_fit="unverified")
    (out/"checks.json").write_text(json.dumps(checks,indent=2))
    (out/"assembly.json").write_text(asm.model_dump_json(indent=2))
    files = {f"geometry/{p.name}":p.read_bytes() for p in out.iterdir()}
    files.update({f"manufacturing/{p.name}":p.read_bytes() for p in [ROOT/"build.py",ROOT/"BOM.csv",ROOT/"README.md"]})
    package = out/"wren4-v0.5.1.fdev.zip"
    export_device_package(asm,package,version="0.5.1",extra_files=files,
                          description="Unpowered fit study only. No flight or structural qualification.")
    report = validate_device_package(package)
    (out/"validation.json").write_text(json.dumps(report,indent=2))
    print(report.get("ok"),checks)
    (out/"SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(out.iterdir())))
    if not report.get("ok"):
        raise ValueError("See validation.json")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
