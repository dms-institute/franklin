# Structural FEA

`attach_structural_solver_report` links structural analysis evidence to a design session.

## Adapters

| Path | Behavior |
|------|----------|
| Honesty / fixture FEA | Hashed `estimated` reports for benchmarks |
| CalculiX (when available) | Real solve; skip without inventing if unavailable |

Never promote language-model confidence to FEA evidence. See `adapters/structural_fea.py`.
