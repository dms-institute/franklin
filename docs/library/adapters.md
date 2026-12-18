# Adapter registry

CAD, physics, motion, FEA, electronics, HDL, and campaign backends sit behind adapters with explicit capability status (`wired`, `partial`, `missing`).

## Surfaces

- Package: `adapters/` (`registry.py`, `cad.py`, `physics.py`, `motion.py`, `structural_fea.py`, …)
- MCP: `list_adapter_capabilities`

Examples: `analytic_cad`, `cadquery_opencascade`, `deterministic_physics`, `mujoco_mjcf`, `franklin_solid_fea`, `scikit_fem_structural` (partial Hex2 on boxes), `electronics_authoring`, `design_campaign_harness`, `franklin_requirements`. Foundations such as OpenFOAM / KiCad / Code_Aster stay `missing` until real backends exist — never invent evidence from a missing adapter.

The robot-design honesty inventory (`get_robot_design_sufficiency`, [PhysIDE vs designing a robot](robot-design.md)) lists those named-missing adapters plus absent, present-but-not-design-of-record, and refused gaps. End-to-end robot design sufficiency is false.

Planned solvers by domain and priority: [Solver roadmap](solver-roadmap.md).
