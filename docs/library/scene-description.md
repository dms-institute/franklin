# Seeing the design

An agent driving Franklin gets numbers and verdicts. It cannot look at the
viewport, so it cannot answer the questions a person answers in one glance: is
that part where I meant it, is the machine the shape I think it is, why does it
look wrong.

That gap has a cost. Building a quadcopter in this repository meant finding —
by writing throwaway scripts that printed bounding boxes — that four landing
feet had been mated *inside* the motors, that a canopy came out a complete
sphere instead of a dome, and that parts claimed to be rendering CAD while
drawing as boxes. Every one is obvious on sight and invisible to a checker,
because the design was geometrically **valid** and visually **wrong**.

```text
describe_scene(session_id)
describe_scene(session_id, relate_to="motor_pod_1")
```

Read `narrative` first — the scene in prose.

## What it reports

**Proportions and extent.** `907 x 907 x 174 mm (wide and flat)`.

**Groups, not a flat list.** Thirty instances in insertion order tell a reader
nothing. Four motors evenly spaced at one radius is a single fact:

```text
4 x printed_motor_pod_43mm in a even ring at radius 342 mm,
    bearings [45, 135, 225, 315] deg
```

**Render state per part** — real CAD, a constructive body with its cuts, or a
plain box. An agent that does not know the difference will describe a box as a
motor.

**Relations**, when you pass `relate_to`: above, below, inside, contains,
outboard of, concentric with, beside — the vocabulary a person uses pointing at
a screen.

```text
motor_1 is above motor_pod_1 (+56 mm z, -0 mm radius)
leg_1 is beside motor_pod_1 (-63 mm z, -67 mm radius)
```

## Anomalies — the point of the feature

| Code | Means |
|---|---|
| `unattached` | Not mated to anything; floats where it was placed |
| `buried` | Almost entirely inside another part, so invisible |
| `coincident` | Two parts at the same point — one port mated twice |
| `far_from_design` | Sits well outside the design's own radius |
| `render_claim_mismatch` | Declares a display status it has no mesh for |
| `unsolvable` | The assembly does not solve, so the viewport is empty |

`render_claim_mismatch` earns its place: it caught two real defects in Franklin
itself. Attached vendor CAD and constructive bodies both survive as a
*parameter* through save/load while their meshes do not, so parts reopened
insisting they were CAD and drawing as blocks.

## What it does not do

- No appearance: colour, finish and lighting are not described.
- No judgement of correctness. A part can be exactly where it belongs and the
  machine still be wrong. This says what is there.
- Bounds are axis-aligned, so a long diagonal part reports a box larger than
  the part.

## Related

- [The engineering method](engineering-method.md)
- [Traceability, branching, lifecycle](lifecycle-explain.md)
