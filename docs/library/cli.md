# CLI

```bash
python3 -m physical_agent --help
pytest
python3 -m physical_agent design-studio
python3 -m physical_agent robot-design-sufficiency --assess
python3 -m physical_agent export-urdf robot-arm --xacro
```

CLI mirrors MCP capabilities for local scripts: sessions, checks, exports, campaigns. Prefer the same honesty rules — no silent defaults.

Entry points and subcommands evolve; `--help` is authoritative for flags.
