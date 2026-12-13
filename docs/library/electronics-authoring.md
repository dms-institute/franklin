# Electronics authoring

Author I/O maps, nets, and electronics packages without inventing pinouts.

## MCP

| Tool | Role |
|------|------|
| `set_io_map` / `check_io_maps` | I/O contracts |
| `connect_net` / `evaluate_electronics` | Nets + eval |
| `write_electronics_package` | Package emit |

Adapter: `electronics_authoring` (wired). `kicad_pcb` remains `missing` until a real backend lands — do not pretend KiCad export exists.
