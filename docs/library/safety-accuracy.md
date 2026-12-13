# Safety, accuracy, estimation

## Functional safety and accuracy

| MCP | Role |
|-----|------|
| `check_functional_safety` | Safety-related requirements |
| `check_tool_accuracy` | Tool / TCP accuracy |
| `check_state_estimation` | Estimation honesty |
| `set_tolerance_scheme` / `check_tolerances` | GD&T-ish schemes |
| `set_hil_sensor_evidence` | HIL sensor attachments |

Modules: `functional_safety.py`, `accuracy.py`, `estimation.py`, `gdt.py`.

## Locked paths

Agent layers must not modify emergency-stop, torque-limit, collision-stop, or authorization code. See [Invariants](invariants.md) and `docs/safety.md`.
