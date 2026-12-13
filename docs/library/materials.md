# Materials and mass

Named materials and mass properties live on instances with **provenance**.

## Surfaces

| Surface | Role |
|---------|------|
| `hardware/materials.py` | Material catalogue + props |
| `hardware/massprops.py` | Volume, CoM, inertia |
| Studio `/api/mass-provenance` | Inspector honesty |

## Faults

Typical mass faults: `mass_unknown`, `mass_declaration_conflict`, `mass_exceeded`.

If density or measured mass is unavailable, status stays `missing` or `estimated` — verifiers must not invent a shop number.
