# Export STEP / STL / DXF / packages

| Artifact | Role |
|----------|------|
| STEP | B-rep source of truth |
| STL | Mesh compile output |
| DXF | Estimated millimetre XY profiles for flat parts (laser/router); not kerf-aware |
| Assembly build package | Bundled shop handoff (includes `profiles.dxf`) |
| Shop kit zip | Studio `GET /api/shop-package` — local disk, size-capped, no S3 |
| Release bundle | Gate-aware emit |
| Design JSON / transcript | Session + replay |

## MCP / CLI

`export_design_step`, `export_design_stl`, `export_design_dxf`, `export_assembly_build_package`, `emit_release_bundle`, `import_geometry` (STEP/STL only). CLI: `export-build-package`, `export-dataset`.

Hashes recorded. STL and DXF do not replace STEP as authority. DXF export is `fidelity=estimated` and never claims `physical_validation`.
