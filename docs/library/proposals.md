# Proposals and AI activity

Studio can stage **AI proposals**: suggested edits that do not apply until accepted.

## Cockpit AI activity (default shell)

The bottom **AI activity** drawer lists allowlisted MCP design transcripts.
Preview dry-runs mutators when live digests match the transcript initials;
**Apply** is one undoable `replace_assembly`; Reject discards the pending
proposal. See cockpit post-1A in `docs/decisions.md`.

## AI mode (opt-in)

Header mode **AI** (not the default landing) swaps the left rail for a chat
panel.

1. If `FRANKLIN_LLM_URL` + API key are set, Propose asks the model for one
   **`batch_design_tools`** call (mini-harness in `studio_ai_harness.py`) —
   an ordered list of allowlisted MCP mutators (≤12). Before that turn,
   Franklin injects an **inventory-first context pack** (batch tools with arg
   hints, compact catalogue builders from `list_parts` / palette, session
   digests/instances/mates/requirements, AI-mode constraints). Franklin
   dry-runs the batch as one digest-gated proposal; Apply/Reject unchanged.
2. If the LLM is unset, rate-limited, or returns an empty/invalid batch,
   Propose falls back to deterministic `morphology_brief` (hand+arm codesign /
   capability stamps). The context pack is still assembled for the response
   meta.
3. Chat never claims `physical_validation`. Evidence stampers / HIL tools are
   not in the LLM allowlist. The model must use only builders listed in the
   pack — dry-run rejects unknown catalogue IDs.

While Propose / Build from goal / Apply run, the AI rail shows a **progress
panel** (current stage + elapsed) fed by a real server `progress` trail and
`GET /api/ai-mode/progress` polls — not a fake spinner.

See also `docs/decisions.md` (Studio AI mini-harness).

## Rules

- A proposal is not a verified design change until applied **and** re-checked
- Applying a proposal mutates the session the same way MCP/CLI mutators do
- Rejected proposals leave the assembly unchanged
- Missing evidence stays missing in chat transcripts and proposal panels

## Campaign tie-in

Design campaigns may emit checkpoints that surface as proposals or structured revise plans. See [Campaigns](campaign.md).

## Related

- [Revise](revise.md)
- [MCP design](mcp-design.md)
- [Studio](studio.md)
