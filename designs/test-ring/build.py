"""Single-line test ring: one perimeter, a few layers. Checks LAN send, first
layer and extrusion on a Bambu printer in a couple of minutes."""
import sys
from pathlib import Path
import cadquery as cq

OUT = Path(__file__).parent / "out"
D, WALL, H = 5.0, 0.25, 2.0   # 5 mm ring, one 0.2-nozzle line, 2 mm tall (20 x 0.1 mm layers)
ring = cq.Workplane("XY").circle(D / 2).circle(D / 2 - WALL).extrude(H)
OUT.mkdir(exist_ok=True)
stl = OUT / "test_ring.stl"
cq.exporters.export(ring, str(stl), tolerance=0.01, angularTolerance=0.05)
if "--slice" in sys.argv:
    from physical_agent.hardware.bambu_profiles import slice_bambu
    print(slice_bambu(str(stl), "bambu_p1s_0.2", "pla",
                      output=str(OUT / "test_ring_P1S-0.2_PLA.gcode.3mf"),
                      process_overrides={"wall_loops": "1", "top_shell_layers": "0",
                                         "bottom_shell_layers": "0",
                                         "sparse_infill_density": "0%",
                                         "enable_support": "0", "brim_type": "no_brim",
                                         "skirt_loops": "0"},
                      quick_start=True))
