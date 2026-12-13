# Simulation overview

Franklin uses MuJoCo-backed worlds for:

1. **Task loop** — e.g. block-move benchmark (`start_session` → observe → execute → judge)
2. **Design session sim** — `simulate_session` / analyse on the live assembly

Success predicates are geometric / state-based. Saying the task is done does not make it done — call `judge` or the design verifier.

## Related

- [Block-move](block-move.md)
- [Hands / grasp](hands.md)
- [Vision](vision.md)
