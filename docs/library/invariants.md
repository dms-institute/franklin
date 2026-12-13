# Invariants and safety

From `AGENTS.md` (always apply):

1. Agents propose; deterministic verifiers decide
2. Missing stays `missing` or `estimated` — never invent evidence
3. SI at boundaries; retain source units in evidence
4. Store seeds; hash artifacts
5. CAD / physics / motion / tutorial / dataset behind adapters
6. Explicit preconditions, effects, checks, failure modes, recovery
7. Instructions/datasets from verified operation traces
8. No purchasing, unrestricted fab, weapons, targeting, autonomous engagement, hazardous bio/chem
9. Agents must not modify e-stop, torque-limit, collision-stop, or authorization paths
10. Writes stay within local allowlists

Development loop: inspect tree → small batches → fixtures → `pytest` + `physical_agent --help` → update `docs/decisions.md` / `docs/status.md`.
