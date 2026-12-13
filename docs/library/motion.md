# Motion checks

`check_motion` exercises declared drives and joint limits against the assembly kinematics / MuJoCo-backed motion adapter.

## What it answers

- Can the driven DOF travel through the required range?
- Do limits and mates contradict the requirement?
- Structured failure cause + recovery options when not

Unreachable poses are rejected without pretending success. See also block-move task motion in [Simulation overview](simulation.md).
