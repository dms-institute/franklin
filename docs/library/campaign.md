# Design campaigns

A **design campaign** is a multi-checkpoint agent loop: goal → playbook → iterative edit/verify → recorded checkpoints under `runs/design_campaigns/`.

## Why

Single-shot `design_machine` is not enough for shop contracts. Campaigns encode stages (skeleton, drive, requirements, motion pass, fab readiness) with explicit fail-and-fix.

## Surfaces

- MCP campaign tools + `design_campaign` prompt
- Studio Tools → Design Campaign
- CLI / harness: `hardware/design_campaign.py`

Each checkpoint stores evidence hashes; agents propose, verifiers at each gate decide.

Built-in `shop_kit_linear_axis` adds a local-disk shop zip after the stroke contract passes. No S3.
