# Rooms made of math shapes

An experiment beside the current house view, which it does not touch or replace.
Each object is one recipe: a distance function built from simple shapes, cuts,
bends and sine waves. That recipe is drawn on the graphics card, compiled to C
for contact in MuJoCo, evaluated in the page for the ball and the walker, and
voxelised for Franklin's strength check. Edit it once and all four change.

| File | What it does |
|---|---|
| `room.py` | The made-up room, as recipes. `build(holes)` cuts holes in the table |
| `shapes.js` | Turns a recipe into a GLSL or JavaScript distance function |
| `engine.js`, `light.*` | Draws the recipes; bakes the soft light |
| `world.js`, `robot.js`, `app.js`, `page.html` | Walking, the ball, live holes, the arm replay |
| `physics.py`, `chore.py` | The same recipes in MuJoCo; the drawer, mug and hole tests |
| `triangles.py` | The same room as triangles in convex pieces, for comparison |
| `scan.py` | Fits a base shape plus waves to a scan, against two same-size alternatives |
| `touch_test.py` | How exact and how costly each contact method is, on the same poses |
| `strength.py` | Presses on the table top, whole or cut |
| `bundle.py` | Packs everything into one page that needs no network |

## Using math shapes elsewhere in Franklin

The contact finder is not tied to this room. It lives in
`physical_agent/hardware/shape_contact.py` (and `.cpp`), and needs a C++ compiler.

```python
from physical_agent.hardware import shape_contact

xml, how = shape_contact.world([
    {"name": "ring", "density": 600, "at": [0, 0, 0.3],
     "recipe": {"op": "torus", "major_m": 0.05, "minor_m": 0.01, "centre": [0, 0, 0]}},
])
```

- In a Franklin `World`, give a `WorldGeom` `shape="equation"` and a `recipe`.
- For a robot, `compile_articulated(..., true_shapes=True)` lets parts touch as
  they are, not as boxes. It is off by default. Lofted parts still use a box.
- `gap_m` sets how far apart surface points are laid. Wider is faster, and can
  miss features smaller than the gap on both shapes. Depth and direction always
  come from the equations.
- Balls, boxes, capsules and cylinders are handed to MuJoCo as its own shapes.

Known limits: at most eight contacts per pair; where two sharp edges cross, the
push follows the nearer face; when one thin wall is pushed far into another, the
way out is a best guess; things are rigid.

What a simulator says here is not physical validation. Densities and friction are
declared. The arm in the page is a replay of the MuJoCo run. Cloth and leaves that
sway in the page are decoration, not a cloth simulation.
