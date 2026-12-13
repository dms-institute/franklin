# Closing the loop

Franklin was strong at rejecting designs that violate constraints and at
simulating them, and weak at the two steps that connect a prediction to
reality. These five features fill the gaps named in
[the engineering method](engineering-method.md).

| Loop step | Was | Now |
|---|---|---|
| 2. Generate candidates | no general tool | `candidates.search` |
| 3. Predict | **absent** | `record_prediction` |
| 5. Preserve what is solved | digests only | maturity stages |
| 7. Correct the model | two narrow hooks | `record_measurement` + back-propagation |
| — cite a number | parts only | `cite_computation` |

## Prediction ledger

Record what a model expects **before** the answer is known, then what happened.

```python
record_prediction(assembly, subject="shoulder", quantity="continuous_torque_nm",
                  expected=2.0, unit="N.m", basis="momentum_theory_eta_0.72")
record_measurement(assembly, subject="shoulder", quantity="continuous_torque_nm",
                   value=1.2, unit="N.m", method="bench_test",
                   content_sha256=..., source="dyno run 4")
```

Session tools: `record_prediction`, `record_measurement`,
`reconcile_predictions`.

**A prediction cannot be recorded after its measurement.** The ledger refuses
it. A prediction entered with the answer in hand scores perfectly, teaches
nothing, and is indistinguishable from an honest one in the stored record.

**A physical measurement needs `content_sha256`.** `bench_test`,
`instrumented_run`, `inspection` and `manufacturer_test_report` all require the
hash of the source record. `simulation` does not — and stays `estimated`
however good it is.

### Back-propagation is the point

Every prediction carries a `basis`: the model that produced it. When a
measurement contradicts one prediction, every *other* prediction on that basis
is now suspect, measured or not.

```text
momentum_theory_eta_0.72: worst -40.0% (optimistic)
   contradicted by ['shoulder::continuous_torque_nm']
   unverified dependents ['elbow::continuous_torque_nm']
```

One bench test invalidated a prediction nobody had tested. `models_in_question`
returns these worst-first by relative error, and names the `direction` —
`optimistic` (the model over-promised, dangerous) or `conservative` (wasteful).

A measurement never sets `physical_validation`. It moves *that quantity* to
`measured` and puts the model that missed it on notice.

## Design maturity

A stage is a contract on evidence classes. It adds no checks; it states the
standard the existing ones are held to.

| Stage | Standard |
|---|---|
| `concept` | Estimates are fine. Only `missing` blocks. |
| `detailed` | Load-bearing quantities need a published manufacturer figure or better. |
| `release` | The quantities that hurt when wrong need a measurement with an artifact. |

```python
check_maturity(stage="detailed")
```

Rules live in one table (`maturity.RULES`) so the argument about where a
quantity belongs happens in one place. Each gap states *why* it matters.

A passive structure is legitimately complete at `concept`; a driven design with
no continuous torque rating is not. Passing `release` means the numbers are
backed — not that the design is right.

## Citations on computed values

[Engineering citations](engineering-citations.md) cite *parts*. This cites
*calculations*: the clause a number came from and the conditions it holds
under.

```python
cite_computation(assembly, subject="shoulder_shaft", quantity="bending_stress_pa",
                 value=48.2e6, unit="Pa", reference_id="roark",
                 locator="table 8.1 case 1a",
                 assumptions=["small deflection", "prismatic section", "static load"])
```

**Assumptions are mandatory.** An empty list is refused. Every closed-form
result carries conditions, and applying one outside them is the ordinary way a
correct formula produces a wrong design.

**Licensed works cannot be quoted.** Of the shelf in
[Where knowledge comes from](engineering-knowledge.md), only the NASA handbook
is public domain; it permits a short excerpt. Everything else stores the
locator and the derived value, never the source text.

A cited value is `declared` evidence — never `measured`. Reading a number off a
table is somebody else's calculation.

## Candidate search

```python
search({"width_m": [0.03, 0.05, 0.08], "thick_m": [0.012, 0.02, 0.03, 0.04]},
       evaluate, objective_name="mass_kg")
```

Returns every candidate ranked, each carrying the constraints it violated.
Feasible always outranks infeasible regardless of objective: a design that
violates a constraint is not a cheaper design, it is not a design.

**The rejected set is the artifact.** `binding_constraints` counts which
constraint did the rejecting:

```text
binding_constraints: {'deflection': 11, 'stress_sf2': 4}
```

When one code accounts for nearly every rejection, the parameter space is not
the problem — change the topology. A search returning only its winner throws
that away.

Enumeration is sorted, ties break on candidate id, and the report hashes, so a
search replays identically. A candidate that raises is recorded as an error
against itself rather than ending the sweep.

## Vendor CAD for any part

The provenanced CAD registry (`components/catalogue/cad/index.json`) is no
longer aerial-only: `attach_cad_to_part(part, key)` works for any part. Same
rules — digest checked, `shape_vendor` vs `shape_synthetic` distinguished, and
CAD replaces **shape only** while collision, mass and ports stay with the built
part. See [Materials and mass](materials.md).

## What is still missing

- No retrieval. Franklin does not fetch or search the references; you supply
  the locator.
- One measurement per subject/quantity — no repeats, so no statistical
  treatment of spread.
- `search` takes a Python callable, so it is not reachable over MCP.

## Related

- [The engineering method](engineering-method.md)
- [Where knowledge comes from](engineering-knowledge.md)
- [Fidelity and evidence](fidelity.md)
