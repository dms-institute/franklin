# Block-move task loop

MuJoCo task loop over MCP (`franklin-blockmove`):

```text
list_fixtures / list_capabilities
  → start_session → describe_session
  → observe → execute → observe …
  → judge → save_transcript / replay_episode
```

## Rules

- Observe before planning; poses are measured
- Unreachable plans reject without moving
- `execute` does not reset the world
- Identical retries repeat identical failures — read `failure_evidence` and `recovery_options`

CLI: `run-task`, `capabilities`, `verify`, `simulate`, `benchmark`. Package: `task/`.
