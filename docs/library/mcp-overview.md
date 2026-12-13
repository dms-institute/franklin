# MCP overview

Server: `franklin-blockmove`. Two loops share one process:

| Loop | Entry | Cadence |
|------|-------|---------|
| Task | `start_session` | observe → execute → judge |
| Design | `open_design_session` / `open_project` | edit → check_* → export |

Prompts: `design_machine`, `design_revise`, `design_campaign`. Prefer fail-and-fix against verifiers.

- [MCP design tools](mcp-design.md)
- [MCP task tools](mcp-task.md)
- [Campaigns](campaign.md)
- [CLI](cli.md)
