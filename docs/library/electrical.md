# Electrical system model

Machines carry controllers, actuators, sensors, buses, and roles in a system graph.

## MCP

| Tool | Role |
|------|------|
| `check_electrical` | Electrical verifier |
| `set_electrical_role` / `set_homing` / `set_bus_address` | Roles and addresses |
| `inspect_system_graph` / `list_electronics` | Inspect |

Studio: `/api/electrical`, `/api/system-graph`. Modules: `electrical.py`, `electronics.py`, `system_graph.py`.

Incomplete electrical data stays `missing` in fab and release evidence.
