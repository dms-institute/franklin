# Custom geometry

Import external solids into a design session when catalogue primitives are not enough.

## Formats

| Format | Role |
|--------|------|
| STEP | Preferred B-rep source for CAD round-trip |
| STL | Mesh / compile output; not a substitute for STEP as source of truth |

MCP: `import_geometry`. Studio catalogue / file flows attach the same adapter path. Imported geometry is hashed; provenance is retained in the session.

## Honesty

If the importer cannot recover mass properties or materials, those fields stay `missing` or `estimated` — never silently filled.
