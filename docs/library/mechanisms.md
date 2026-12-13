# Mechanism building blocks

Franklin ships library compounds and mutators for shop mechanisms: linear axes, wrists, drive stacks, joint packaging, belts, bearings.

## MCP (selection)

| Tool | Role |
|------|------|
| `add_linear_axis` / `add_wrist` / `add_revolute_joint` | Skeleton compounds |
| `add_motor_drive` / `add_rotary_drive_stack` / `add_joint_module` | Drive packaging |
| `declare_drive` / `size_drive` / `size_actuators` | Actuation |
| `check_mechanism_duty` / `check_bearings` / `check_joint_packaging` | Verifiers |
| `solve_loop_closures` | Closed kinematic loops |

Static compounds: `hardware/static/library/library_{linear_axis,wrist,arm,driven_pivot}.json`.

Generated functional morphology (Propose / `compile_codesign`) is dressed by
default: joint housings, tapered links, covers, cable exits. That is estimated
constructive geometry (`mechanism_dress.py`), not a catalogue product.

See also [Actuators](actuators.md), [Assemblies](assemblies.md).
