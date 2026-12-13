# Calibration, DFM, thermal coupling, HDL binding

Four more gaps from [the engineering method](engineering-method.md), plus the
wire that connects the SystemVerilog tree to a real design.

## Model calibration

[The ledger](loop-closure.md) *detects* that a model is wrong. This *fixes* it.

```python
report = calibrate(assembly, basis="momentum_theory",
                   parameters={"eta": 0.72}, predict=thrust,
                   bounds={"eta": (0.05, 1.0)})
apply_calibration(assembly, report)   # -> momentum_theory@v1
```

Given four measured rotors, it recovers the efficiency the measurements imply
(0.72 assumed → 0.42 fitted) and reports the improvement.

Four guards, each against a specific way calibration lies:

| Guard | Why |
|---|---|
| Underdetermined fits refused | Two parameters and two points drives the residual to zero by construction — that's interpolation |
| A fit that doesn't improve isn't adopted | A model that can't be improved by fitting constants usually has the wrong **form** |
| A point is held back | Training error on a fitted model is not evidence; read `held_out_rms` |
| Old predictions aren't rescored | Adopting bumps the version (`basis@v2`); past verdicts stand |

`stale_predictions` names what was predicted under superseded constants.

## Reliability

Step 8 asks for the target to be reached *reliably*. That's a statement about
spread, so measurements can now be repeated:

```python
record_measurement(..., replicate=True)
reliability(assembly)   # runs, mean, sd, coefficient of variation, verdict
```

One reading returns `insufficient` — not a pass. Three or more with CV ≤ 10%
is `repeatable`; wider is `scattered`. When repeats exist, `reconcile` scores
the prediction against the **mean** and folds the scatter into the tolerance,
because a prediction is a claim about the process rather than about whichever
run was logged last.

## Design for manufacture

`printed.py` covers FFF. This covers the four processes a shop-scale machine
actually meets:

| Process | Catches |
|---|---|
| `machining` | Pocket depth vs cutter diameter; square internal corners (unmillable) |
| `sheet_metal` | Bend radius vs thickness; flange length; hole distance from a bend |
| `injection_moulding` | Draft, wall band, section-change ratio |
| `casting` | Draft, minimum section, hot-tear ratio |

Findings carry `measured` / `required` / `residual` and recovery options, in the
same typed-fault shape as everything else. Features are **declared**, not
inferred — recognising a pocket or a draft angle from primitives is a
feature-recognition problem, and guessing would produce confident nonsense.

Limits are published rules of thumb with the basis named, and a shop with
different equipment can pass its own `ProcessLimits`.

## Thermal–structural coupling

Franklin modelled heat, and modelled ISO 286 fits, and the two never met. A fit
is toleranced at 20 °C; a machine does not run at 20 °C.

```python
check_thermal_fits(assembly, temperature_c=90.0)
```

A 25 mm shaft with 20 µm clearance, at 90 °C:

| Hole | Shaft | 20 °C | 90 °C | |
|---|---|---|---|---|
| aluminium | steel | 20.0 µm | 40.8 µm | loosens |
| steel | steel | 20.0 µm | 20.0 µm | holds |
| steel | aluminium | 20.0 µm | **−0.8 µm** | **seizes** |
| steel | acetal | 20.0 µm | **−99.5 µm** | **seizes** |

Every one of those is correct at 20 °C and invisible to any check taken
separately. Note a hole in an expanding solid gets *larger* — inverting that is
the classic error and it flips every verdict.

Uniform, steady-state, free expansion. Not a transient, and a machine warming
unevenly is often worse than either end state.

## HDL bound to a real design

The SystemVerilog tree modelled a control surface that existed only in its own
testbench: `joint_drive_ctrl` takes `limit_lo_um` / `limit_hi_um` ports and
nothing ever drove them from a machine anybody had designed.

```python
bind_control_hdl()            # session tool
write_design_binding(assembly, out_dir)
```

Emits `franklin_design_pkg.sv` with the design's own limit table, and vectors
that exercise those limits — including commands deliberately outside them,
since a clamp is only tested by asking for something it must refuse.

It refuses rather than lying when: more than 8 joints (`joint_id` is 3 bits, so
truncating would verify the first eight silently), a limit outside signed
32-bit, or zero travel (a clamp with no band makes every downstream assertion
pass trivially).

This fixed a real bug: negative limits were emitted as `32'sd-148969`, which is
not SystemVerilog — the sign must be outside the sized literal, and most limits
on a symmetric joint are negative.

It does **not** generate the controller. The RTL stays a hand-written reference
model of a protocol; this makes it verify *your machine's* protocol.

## Related

- [The engineering method](engineering-method.md)
- [Predictions, maturity, candidates](loop-closure.md)
- [Where knowledge comes from](engineering-knowledge.md)
