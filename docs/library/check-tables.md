# Check reference tables

Non-exhaustive MCP check surface (see live schema for parameters):

| Check | Family |
|-------|--------|
| `check_requirements` | Contract |
| `check_motion` / `check_motion_path` | Kinematics / path |
| `check_design_collisions` | Interference |
| `check_structural_honesty` / FEA attaches | Structural |
| `check_fabrication_readiness` | Fab handoff |
| `check_mechanism_duty` / `check_bearings` / joint checks | Mechanism |
| `check_electrical` / `check_harness` / `check_power_architecture` | Electrical |
| `check_fits` / `check_thermal` / `check_fatigue` / `check_tolerances` | Analysis |
| `check_functional_safety` / `check_tool_accuracy` / `check_state_estimation` | Safety / accuracy |
| `check_completeness` / `check_qualification` | Release gates |
| `check_locomotion_research` / `check_control_hdl_binding` | Research / HDL |

Typed faults live in `faults.py` (`FAULT_CODES`). Examples: `interference_static`, `unstable`, `deflection_excess`, `drive_undersized`, `requirement_unmet`, `pose_inaccurate`, `collision_at_pose`, `path_blocked`.
