# Parameters, constraints, variants

Design sessions can carry named parameters, geometric constraints, and variants.

## Tools

| MCP | Role |
|-----|------|
| `set_design_parameter` | Set / update a named param |
| `add_constraint` / `solve_constraints` | Constraint graph |
| `sweep_design` | Feasible-range sweep |

CLI: `sweep` (desk/chair fixtures). Modules: `parameters.py`, `constraints.py`, `sketch_constraints.py`, `variants.py`.

Rebuild after param changes, then re-run `check_*` — a previous pass is not sticky.
