# Articulated structure and actuation IR

Compilers emit structured IR for articulated machines and actuation programs.

## MCP

| Tool | Role |
|------|------|
| `get_articulated_structure_schema` / `compile_articulated_structure` / `inspect_articulated_structure` | Structure IR |
| `get_actuation_program_schema` / `compile_actuation_program` / `inspect_actuation_program` | Actuation IR |

Studio: `/api/articulated-structure`, `/api/actuation-program`. Modules: `articulated_structure.py`, `actuation_program.py`, `robotics.py`.
