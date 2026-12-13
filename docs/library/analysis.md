# Core design analysis

`analyse` / `analyse_session` bundle interference, stability, deflection, buckling, and related checks.

## MCP

| Tool | Role |
|------|------|
| `analyse_session` / `analyse_design` | Core analysis bundle |
| `analyse_printability` | Print / mesh concerns |
| `verify_design` | Broader verify gate |
| `check_completeness` / `check_fits` / `check_thermal` / `check_fatigue` | Focused checks |
| `fetch_detail` | Expand evidence handles |

Modules: `analysis.py`, `completeness.py`, `fits.py`, `thermal.py`, `loads.py`. CLI: `analyse`.
