# Harness, routing, power

Cable harnesses, routes through motion, and power architecture are first-class checks.

## MCP

| Tool | Role |
|------|------|
| `scaffold_harness` / `check_harness` / `check_harness_through_motion` | Harness |
| `set_pin_map` / `write_harness_package` | Pins + package |
| `check_cable_routes` | Routing |
| `check_power_architecture` / `set_duty_schedule` / `set_converters` / `check_regeneration` | Power |

Modules: `harness.py`, `routing.py`, `power_architecture.py`.
