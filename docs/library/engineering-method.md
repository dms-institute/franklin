# The engineering method

Engineering is general problem solving applied to the physical world:

```
engineering = search through constructible designs
            + reasoning under constraints
            + empirical correction
```

You begin with a desired state, a current state, constraints, the actions and
components available, and a model of reality that is wrong in ways you have not
found yet. Franklin is an attempt to provide the loop that closes that gap. It
does not close it for you.

## The loop

| Step | What it means here |
|------|--------------------|
| **1. Decompose** | Name the subproblems — structure, drive, power, control, assembly. They fail independently, so track them independently. |
| **2. Generate candidates** | More than one, per subproblem. A single candidate is a commitment, not a choice; two let a constraint decide. |
| **3. Predict** | Before calling a checker, say what you expect it to report. Write the number down. |
| **4. Reject on constraints** | Read the typed fault: `measured`, `required`, `residual`. The residual says whether to adjust the candidate or abandon it. |
| **5. Combine, and keep what is solved** | A verified torque bound, a mount that clears packaging, a harness that fits — each shrinks the remaining problem space. |
| **6. Build or simulate** | Compile it, place it, run it against the oracle rather than against your own expectations. |
| **7. Correct the model** | When a checker surprises you, the surprise is about your model of the situation, not only about the design. |
| **8. Repeat until reliable** | Not until one run passes. |

## Why the physical world is the final evaluator

A mathematically coherent design still fails because the model omitted
friction, tolerances, heat, fatigue, wiring, assembly access, or human misuse.
This is the whole reason `missing` is a first-class result in Franklin and why
`physical_validation` stays false until something physical closes it.

When a check reports one of those as missing, that is a hole in the design, not
a formality to be waived. See [Fidelity and evidence](fidelity.md).

## Why partial solutions matter most

Step 5 is the one most often skipped, and it is where the leverage is.

Good engineering **preserves solved constraints while modifying the unresolved
parts**. When you revise, change the unresolved part and leave the solved parts
alone. Re-deriving a whole design to fix one joint throws away evidence you
already paid for.

Franklin is built to make that cheap and to make its violation visible:

- `design_sha256` and `scene_sha256` separate "evidence changed" from
  "geometry changed", so a regression cannot hide inside an evidence update.
- Requirement satisfaction edges in the system graph show what is already
  standing.
- Episodes and evidence ledgers keep the record of what has already been
  established.

Anything that silently invalidates a solved sub-problem — a digest that moves
with no stated reason, an evidence class that quietly upgrades itself — is
treated as a defect rather than noise, because it destroys work already done.

## The one rule about requirements

Never revise the requirement to meet the design. Revise the design, or state
plainly that the requirement cannot be met with the components available. That
second answer is a real engineering result and often the useful one.

See [Traceability, diagnose, revise](revise.md) for the tools that enforce this.

## Related

- [Where knowledge comes from](engineering-knowledge.md)
- [Fidelity and evidence](fidelity.md)
- [Requirements and typed faults](requirements.md)
- [Invariants](invariants.md)
