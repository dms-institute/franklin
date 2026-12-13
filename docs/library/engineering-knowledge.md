# Where knowledge comes from

There is no single universal engineering handbook, because a robot combines
mechanical design, electronics, controls, software, manufacturing, safety and
systems engineering. Knowledge enters Franklin in layers, ordered by how much
each one can actually settle:

```
handbooks → design methods → component datasheets → calculation and simulation → physical testing
```

A handbook tells you **how to size a bearing**. A manufacturer's catalogue
tells you **which bearing exists**. A physical test tells you **whether the
assembly works**. Each layer constrains the next, and none substitutes for the
one after it.

## The general layer

A deliberately short shelf covers most of what a first robot needs.

| Reference | Covers | Licence |
|-----------|--------|---------|
| NASA Systems Engineering Handbook | Requirements, decomposition, trade studies, verification, validation, lifecycle | **Public domain — usable directly** |
| Machinery's Handbook | Threads, fits, tolerances, fasteners, gears, bearings, materials, machining | Copyrighted |
| Marks' Standard Handbook for Mechanical Engineers | Broad mechanical calculations and engineering data | Copyrighted |
| Shigley's Mechanical Engineering Design | Shafts, bearings, gears, springs, bolts; fatigue and failure | Copyrighted |
| Roark's Formulas for Stress and Strain | Closed-form beams, plates, columns, torsion | Copyrighted |
| The Art of Electronics | Practical circuit design, power conversion, interfaces, real component behaviour | Copyrighted |
| Springer Handbook of Robotics | Kinematics, dynamics, control, sensing, manipulation, locomotion, planning | Copyrighted |

Franklin already encodes fragments of this layer directly — ISO 286 fits, ISO
273 clearance holes, ISO 898-1 property classes, ISO 281 bearing life — as
tables with the standard named. Those are specifications, not handbook text.

## The specific layer

Handbooks are only the general knowledge layer. A real design also needs:

- current motor, battery, sensor and controller datasheets
- manufacturer application notes
- STEP models and exact component dimensions
- material and 3D-printer-specific test data
- the applicable safety and electrical standards
- **previous design failures and physical test results**

That last one is the only layer Franklin generates itself, and it is why
episodes, evidence ledgers and hashed transcripts are worth keeping. It is also
the layer nobody else can supply you.

## Retrieve, do not recall

For each design decision:

1. Retrieve the relevant section.
2. Extract the equation **and its stated assumptions**.
3. Run the calculation.
4. Cite the source.
5. Attach the result to the part or requirement it justifies.

An equation applied without its assumptions is how a coherent design fails in
the shop. Retrieval also keeps the context window for the design rather than
the library.

[Engineering citations](engineering-citations.md) is the mechanism for step 4 —
the `engineering-guidelines` campaign requires every procured part to carry a
published source, with `handbook` as one of its citation kinds.

## Licensing is a hard constraint

Everything on the shelf above except the NASA handbook is copyrighted. Use
licensed copies or licensed database access.

Store the **derived value with a citation** — designation, table or clause,
edition, page — never bulk-copied handbook text or reproduced tables. A
citation that lets a licensed reader check the number is worth more than a copy
of it, and it is the only form that stays lawful.

## What is not built yet

Franklin has **no retrieval layer** and **no citation field on computed
results**. Until it does:

- a figure taken from a reference is `declared` evidence, with the source in
  its provenance string
- it is not `measured`, and not `computed` unless Franklin ran the calculation
  itself

Wiring retrieval into the design loop — so a sizing decision cites the clause
it came from — is one of the larger open pieces of work.

## Related

- [The engineering method](engineering-method.md)
- [Engineering citations](engineering-citations.md)
- [Fidelity and evidence](fidelity.md)
- [Materials and mass](materials.md)
