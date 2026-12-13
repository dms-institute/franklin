# MCP design tools

Design-loop tools (non-exhaustive; inspect the live MCP schema for parameters):

| Tool | Role |
|------|------|
| `open_design_session` | Empty, `sample=`, or `path=` |
| `open_project` | Multi-document project → live session |
| `list_parts` / `add_part` / `import_geometry` | Catalogue + custom solids |
| `get_robot_design_sufficiency` | Honesty inventory vs end-to-end robot design (verdict is false) |
| `place_instance` / `mate_parts` / `declare_drive` | Assembly edits |
| `set_requirements` / `check_requirements` | Contract |
| `check_motion` / `check_design_collisions` / `analyse_session` / `simulate_session` | Verifiers / sim |
| `apply_revise` / `set_mate_limits` | Apply-capable revise |
| `export_design_step` / `export_design_stl` / `export_design_dxf` / `export_design_urdf` | Artifacts (STL = mesh compile; DXF = estimated flat profiles, optional kerf inset, importable as a pad; URDF = estimated AABB mate tree, optional xacro wrapper) |
| `set_conops` / `set_vv_plan` / `record_eco` / `set_iso12100_register` / `set_product_cm` / `set_regulatory_dossier` | Declared systems records; V&V pass requires evidence hash; ISO 12100 / regulatory cannot be certified |
| `pattern_instances` / `unfold_sheet_metal` / `measure_geometry` / `ballooned_explode` | World copies, brake unfold, AABB measure, numbered explode |
| `reorder_custom_features` / `suppress_custom_feature` | Feature-tree edits |
| `run_structural_fea` / `mesh_independence_study` / `plate_buckling` | Prismatic Hex2 / two-mesh delta / plate screen; not certified |
| `screen_control_bandwidth` / `screen_scanner_reach` / `set_fluid_circuit` / `interpolate_material_e` | Mode-fraction bound; `S=vT+C`; optional `P·Q` leak; linear E(T); none are measured plants |
| `save_design` / `save_design_transcript` | Persist + episode |
| `undo_design` / `redo_design` / `remove_instance` | Recovery |
| `replay_design_transcript` | Re-exec without agent |
| Design campaign tools | See [Campaigns](campaign.md) |

Verifiers run on the **live session**, not only named samples.
