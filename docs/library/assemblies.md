# Assemblies, parts, mates, drives

A **design session** is an editable assembly graph.

## Building blocks

| Element | Role |
|---------|------|
| Part / instance | Placed body with frame and geometry ref |
| Mate | Constraint between instances (`fixed`, `prismatic`, `revolute`, …) |
| Drive | Declared actuation on a joint (who moves what) |
| Requirement | Contract the assembly must satisfy |
| Joint limits | Travel min/max used by motion and revise |

## Machine vs fixture

- **Machine** — at least one driven joint (`declare_drive`) and motion requirements
- **Fixture** — typically fixed mates; still subject to collision / fab checks

## Edit surface

Studio viewport + inspector, MCP (`add_part`, `place_instance`, `mate_parts`, `declare_drive`, …), and CLI design commands all mutate the same session model.

## Related

- [Requirements](requirements.md)
- [Custom geometry](custom-geometry.md)
- [Revise](revise.md)
