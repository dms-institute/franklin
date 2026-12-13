# MCP task tools

Block-move / task-loop tools:

| Tool | Role |
|------|------|
| `start_session` | New task world |
| `describe_session` | Static description |
| `observe` | Measured state |
| `execute` | Validated plan → actuation |
| `judge` | Success predicate on simulator state |

Always read failure evidence before retrying. See [Block-move](block-move.md).
