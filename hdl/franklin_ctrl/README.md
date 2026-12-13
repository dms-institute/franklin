# Franklin control HDL (SystemVerilog)

Estimated verification model of Franklin's **in-scope Control** surface:

| Block | Role |
| --- | --- |
| `task_loop_fsm` | observe → validate → execute → judge |
| `plan_validator` | reject empty / unreachable plans before actuation |
| `operation_sequencer` | fire plan ops one-by-one; host returns done/fault |
| `objective_judge` | block-in-container ∧ at-rest ∧ released |
| `objective_scoreboard` | expected vs actual pass/fail at episode end |
| `joint_drive_ctrl` | limit clamp, track, optional pose commit |
| `safety_latch` | sticky e-stop; unauthorized clear ignored |

**Out of scope:** whole-body control, gait, perception hardware deploy.

**Fidelity:** `estimated` — not silicon-validated. Mass/friction/contact gains stay
uncalibrated; this locks protocol contracts that the Python task loop already
enforces.

## Layout

```
include/franklin_pkg.sv   types, SI um encoding, helpers
if/                     optional SV interfaces (docs / future bind)
rtl/                    synthesizable reference RTL (port-based)
sva/                    protocol assertions
tb/                     directed self-checking TB
filelist.f              compile order
Makefile                lint | vectors | sim | sim-docker
```

## Run

```bash
# Always available (no simulator):
make -C hdl/franklin_ctrl lint
make -C hdl/franklin_ctrl vectors
PYTHONPATH=src pytest tests/unit/test_hdl_ref_model.py
pa hdl-lint
pa hdl-vectors

# Verilator (host or Docker) — preferred HDL sim path:
make -C hdl/franklin_ctrl sim-docker   # uses verilator/verilator:latest
make -C hdl/franklin_ctrl sim          # host verilator --binary
```

Icarus Verilog is **not** the sim target: its SystemVerilog package/struct support
is incomplete for this tree. Verilator 5 `--binary` is the checked path.

Positions are micrometres (`1 um = 1e-6 m`) at the HDL boundary.
