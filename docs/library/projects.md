# Projects and subassemblies

Franklin supports **multi-document projects**: a top-level machine composed of subassemblies that open as live design sessions.

## Concepts

| Term | Meaning |
|------|---------|
| Project | Named multi-document workspace on disk |
| Document / subassembly | One assembly graph file within the project |
| Live session | `open_project` (MCP) or Studio project open promotes a document into an editable session |

## Typical flow

1. Create or open a project
2. Add / select a subassembly document
3. Edit that document as a normal design session
4. Save; parent project retains references

Subassemblies keep mate/drive/requirement scope local unless you explicitly compose them at the parent level.

## Related

- [Assemblies](assemblies.md)
- [MCP design](mcp-design.md) — `open_project`
