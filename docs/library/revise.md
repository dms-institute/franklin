# Traceability, diagnose, revise

When a check fails: diagnose → plan → apply → re-check. Do not re-assert success in prose.

`apply_revise` auto-applies only unambiguous kinds: `joint_travel_min`, prismatic `reach_span_min_m`, free `link_length_min_m`. Other kinds stay plan-only. Requirements are never weakened.

## MCP

| Tool | Role |
|------|------|
| `diagnose_design` | Structured fault read |
| `plan_revise` / `apply_revise` | Propose and mutate |
| `set_mate_limits` | Joint travel limits |
| `record_revise_cycle` / `link_requirement_evidence` | Traceability |
| `attach_evidence` / `list_evidence` | Evidence handles |

Campaigns wrap this loop across checkpoints — see [Campaigns](campaign.md). Modules: `revise_loop.py`, `revise_mutators.py`, `traceability.py`, `proposal_apply.py`.
