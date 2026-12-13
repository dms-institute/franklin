# Refactoring, modal analysis, and boards

Three more gaps closed, each named in the assessment of what separates a very
good PhysIDE from a full one.

## Refactoring with impact analysis

Franklin could analyse a design far better than it could edit one. There was no
`rename_instance`, so renaming a joint meant hand-editing the instance, its
mates, its drive, the requirements naming it, the bindings driving it, and the
packaging records — with nothing to say when one was missed.

```python
refactor_impact("upper_arm")        # what refers to it, changes nothing
rename_instance("upper_arm", "humerus")
```

The design rests on one admission: **this module does not know every place an
instance id can appear.** Modules stash records in `parameter_records` freely,
and blindly rewriting every matching string would corrupt notes, provenance and
URLs that happen to contain the name. So it reports two classes:

| Class | Treatment |
|---|---|
| `known` | Keys whose meaning is understood — rewritten |
| `ambiguous` | Keys that *sometimes* hold an instance id (`subject`) — rewritten, and called out |
| `unclassified` | Anything else — **found and left alone** |

A rename **refuses** by default when unclassified references exist, because
updating some and not others leaves a design that looks edited and is broken in
a way nothing reports. Read the list, then either register the key in
`INSTANCE_ID_KEYS` or pass `allow_unclassified=True`.

`reverify` names what has to be checked again — interference, drive sizing,
packaging, and each affected requirement by id. That is the re-verification
scope an edit creates, and it is what "preserve solved constraints" needs to be
actionable.

`replace_part` swaps a part while keeping the id, mates and tree position. It
**refuses a replacement missing the ports existing mates use** — otherwise the
failure surfaces much later as an unsolvable assembly.

A rename leaves `scene_sha256` unchanged, which is correct: renaming is not an
edit to the machine.

## Modal analysis

`fea` solved statics; `fea_solid` listed "dynamics, modal response" among the
things it did not do. That is the gap that breaks machines passing every other
check — a frame whose first bending mode lands on a drive harmonic shakes
itself apart while deflection, stress and margin all read fine.

```python
check_modes(nodes, members, sections, supports, count=6,
            excitations={"motor_shaft": 47.0})
```

Assembles the same 12-DOF frame elements `fea` builds, adds the **consistent**
mass matrix, and solves `K φ = ω² M φ` on the free DOF. Consistent rather than
lumped on purpose: lumping understates frequencies, which makes a design look
further from a harmonic than it is.

Validated against the analytic cantilever to **0.01%** on three independent
modes — weak-axis first, strong-axis first, and weak-axis second. Getting mode
one right proves little; a mass matrix can do that and be wrong above it.

**This caught a real bug in itself.** The torsional inertia term needs the
polar second moment (m⁴); an area (m²) is dimensionally wrong by two powers of
length, and it planted a spurious mode *below* the real first bending mode —
the exact wrong direction for a check whose job is finding the lowest
frequency.

Undamped, small-displacement beam elements. No damping, so resonance amplitude
is not predicted — only where the resonances are.

The frame model is passed explicitly, as `solve_frame` does. There is no
assembly→frame extractor, because deciding which instances are structural
members and what restrains them is a modelling judgement.

## Boards

`electrical` models the machine's wiring and stops at the connector. The copper
on the other side had no representation, so a design could specify a 40 A motor
bus and a board that cannot carry it.

```python
check_board(traces, vias, mains=False)
```

| Check | Basis |
|---|---|
| Trace width / temperature rise | IPC-2221, external and internal |
| Voltage drop | Copper resistivity, temperature-corrected |
| Conductor spacing | IPC-2221 B1 |
| Creepage (opt-in) | IEC 60664-1, pollution degree 2 |
| Annular ring, via aspect ratio | IPC class 2 |

Board drop is reported because it is **in series** with the harness drop
`electrical` already computes — the load sees the sum.

**Spacing is IPC-2221, not IEC 60664.** Using the mains creepage table demanded
0.6 mm between two 5 V logic traces, which fails every digital board ever
fabricated: those tables start at 50 V and clamping below applies a
mains-insulation rule to signal routing. `mains=True` opts into the stricter
rule when a board genuinely carries mains.

Not PCB CAD: no placement, routing, Gerbers, stackup, impedance or EMC.

## Related

- [The engineering method](engineering-method.md)
- [Calibration, DFM, thermal coupling](calibration-dfm.md)
- [Electrical system model](electrical.md)
- [Structural honesty and FEA](structural.md)
