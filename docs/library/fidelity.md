# Evidence and fidelity vocabulary

| Status | Meaning |
|--------|---------|
| `measured` | From instrumented / sim-measured path with hash |
| `manufacturer` | Vendor-stated |
| `declared` | Author-declared in session |
| `estimated` | Model estimate — must stay labeled |
| `external_fea` | Attached external solve |
| `missing` | Unknown — do not fill |

`HASH_REQUIRED_STATUSES` force artifact hashes. Adapters must keep `physical_validation=False` unless a real validation path ran. MCP: `attach_evidence`, `list_evidence`, `set_structural_fea`, `set_qualification_profile`, `check_qualification`.
