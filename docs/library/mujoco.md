# MuJoCo scenes and assembly MJCF

Design and task simulation share MuJoCo-backed adapters.

## Surfaces

| Surface | Role |
|---------|------|
| `simulate_session` / `simulate_design` / `simulate_design_motion` | MCP sim |
| `sim-assembly` | CLI |
| `hardware/mjcf.py`, `sim/` | Emit / run |
| Adapter `mujoco_mjcf` | Partial wiring |

Optional dependency: `mujoco`. Missing backend → explicit skip/fail, not invented trajectories.
