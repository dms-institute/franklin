# Aerial physical programs

Aerial design is a grounded program: propulsion pick → sizing → wind sweep → seeded 6-DoF flight traces.

## Surfaces

- MCP: `design_aerial_vehicle`
- CLI: `design-drone` (`--payload-kg`, `--rotors`, wind/flight flags)
- Modules: `aerial.py`, `aerial_build.py`, `sim/aerial.py`

Fidelity is **estimated** (no CFD certification path). Hashed traces only — do not treat flight sim as measured flight-test evidence.

Single-prop (`rotor_count=1`): API default `attitude_actuation=none` refuses the
differential-thrust mixer; `control_vanes` / `reaction_torque` enable an
estimated actuator path (`estimated_control_vanes` /
`estimated_reaction_torque` fidelity). Autonomy defaults to estimated vanes.
`physical_validation` stays false. Build packages list ISO fasteners from
`fastener_schedule` and omit zero-length arms from the cut list.
