# Traceability, branching, lifecycle, retrieval

The last of the gaps between a very good PhysIDE and a full one.

## Why is this number what it is?

Franklin told you *what* failed. It never told you what produced a value.

```python
explain_value("upper_arm", "mass_kg")
```

```
mass_kg of upper_arm = 0.0947588 kg  [volume x density]
  volume_m3 of upper_arm = 3.50959e-05 m^3  [union of solids, cuts applied in order]  (measured)
     13 primitive(s), 0 subtractive
  density_kg_m3 of 6063-T5 aluminium = 2700 kg/m^3  [material table]  (handbook)
```

`weakest()` finds the poorest-evidence leaf — what the value actually rests on,
which is usually not the thing being complained about.

**A recorded measurement outranks the model, and keeps it visible.** Weigh the
part and the explanation leads with the measurement and shows the derivation
beneath it. On a sample that immediately surfaced a 2× discrepancy — 0.191 kg
measured against 0.095 kg modelled.

**Explainers are registered, not inferred.** An unregistered quantity says so
and lists what is known. A plausible-looking wrong derivation is worse than
none, because the whole point is a chain you can trust.

## Branch and merge

```python
ours, theirs = branch(base, "ours"), branch(base, "theirs")
merged, report = merge(base, ours, theirs)
```

Three-way and **structural**, not textual. The units are what a design is made
of: instance, mate, requirement, drive. Two people can work on the arm and the
base without conflict, and cannot both quietly redefine the shoulder.

| Situation | Result |
|---|---|
| One side changed it | applied |
| Both changed it identically | `concurrent_agreements` — a signal, not a conflict |
| Both changed it differently | **conflict**; merged design is `ours` untouched |

A partial merge is worse than none: it produces a design that looks reconciled
and is not.

Merged units are replaced **in place**. Removing and re-appending would reorder
the list, and order is part of what design digests hash — so a one-ratio change
would shift every downstream hash for a reason invisible in the diff.

`record_change` attaches an ECO: a **required** reason, the change set, and the
`reverify` scope it creates. A revision with no stated reason is a file save.

## Wear

Archard's law, `V = k F L / H`, for the sliding contacts bearings don't cover.

At 200 N over 600 km (a 300 mm stroke, 10⁶ cycles):

| Pair | Depth lost | |
|---|---|---|
| steel on steel, lubricated | 30 µm | consumable |
| steel on polymer | 6 mm | worn out |
| steel on steel, dry | 300 mm | worn out |

Coefficients span 10⁴ across pairs, which is why this is a screen — "this rail
is consumable at this duty" — not a service interval. Without an allowable
depth the verdict is `unquantified`, never a pass.

## Obsolescence

```python
set_supply_status(assembly, instance_id="motor_base", status="obsolete")
check_supply(assembly)
```

`obsolete` or `last_time_buy` **with no second source** blocks. Franklin does
not query distributors — availability rots and is unverifiable from inside a
design tool — but it will hold what somebody found out and refuse to let it sit
quietly in a BOM. Parts nobody checked are reported as `unchecked`: an
unchecked part is not an available one.

## Service access

```python
check_service_access(assembly, "column", direction=(0, 0, 1))
```

Sweeps the part's collision box along the withdrawal direction against every
other instance. Conservative by construction: it will occasionally report a
blockage a real part could be wiggled past, and it will not miss one. Answers
the insertion-path question too — the same sweep run the other way.

## Retrieval

```python
search_references("M6 clearance hole diameter")
```

Searches the corpus that genuinely exists locally: the docs library, and the
standards Franklin already encodes (ISO 273, ISO 898-1, ISO 286, ISO 281,
IPC-2221) as facts with the standard named.

**It does not pretend to reach the licensed shelf.** A query aimed at Roark or
Shigley returns `offline_references` naming them rather than a confident
near-miss from the local docs — a retriever that quietly answers from the wrong
source is worse than one that admits the gap, because its citation will look
correct.

`cite_from_search` closes the loop — retrieve, then cite — and **refuses when
nothing matched** rather than attaching an invented locator.

## Telemetry

```python
ingest_telemetry(subject="turret", quantity="torque_nm",
                 samples=[...], unit="N.m", content_sha256=...)
```

Each sample becomes a ledger replicate, so spread survives into the verdict
instead of being averaged away at the door. `instrumented_run` requires a
content hash like any physical method. Five samples of a 2.0 N·m torque came
back `repeatable` at CV 0.079.

## Related

- [The engineering method](engineering-method.md)
- [Predictions, maturity, candidates](loop-closure.md)
- [Refactoring, modal, boards](refactor-modal-pcb.md)
- [Engineering citations](engineering-citations.md)
