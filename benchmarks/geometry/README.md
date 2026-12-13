# Geometry fixtures for M-PIDE-CAD

Committed STEP files loaded through the CadQuery CAD backend in tests.

| File | Contents | Kernel frame |
| --- | --- | --- |
| `box_a.step` | 40 mm cube, centred at origin | millimetres |
| `box_b.step` | 40 mm cube, centred at origin | millimetres |
| `bearing_boss.step` | Flange + hub + Ø10 mm bore (curved) | millimetres |

These are real OpenCascade STEP exports. Import measures the B-rep AABB
(for estimated MuJoCo collision) and tessellates the solid at 0.05 mm / 0.1 rad
for high-resolution display. The display mesh is not embedded in saved design
documents; it is re-tessellated from the source path on load.
