# What Franklin is

Franklin is a **Physical IDE** for shop-scale machines: design an assembly, verify it against a contract, simulate motion, and hand off fabrication evidence — with agents proposing and verifiers deciding.

It is not a CAD replacement, a generic robot framework, or a purchasing pipeline. See [PhysIDE vs designing a robot](robot-design.md) for the typed gap inventory versus an end-to-end robot design stack. The product surface is:

1. **Design session** — editable assembly graph (parts, mates, drives, requirements)
2. **Verifiers** — requirements, motion, collisions, electronics, fabrication readiness
3. **Simulation** — MuJoCo task worlds and design-session physics
4. **Agents** — MCP tools + CLI; propose edits, never invent evidence
5. **Fabrication** — STEP/STL export and readiness reports with honest gaps

**How you run it:** install this repo and open Studio at
`http://127.0.0.1:8788/`. The public demo at physide.org is not the product.
See [Install](install.md).

## Core loop

```text
open / load  →  edit  →  check_*  →  revise  →  export / campaign
```

Studio (browser), MCP (agents), and CLI (`physical_agent`) share the same session model. Saying a requirement is met does not make it met — call the verifier.

## Non-negotiables

| Rule | Meaning |
|------|---------|
| Agents propose; verifiers decide | UI and agents never self-certify |
| Missing stays missing | No silent defaults dressed as measured |
| SI at boundaries | Normalize units; keep source unit in evidence |
| Seeds + hashes | Every random seed stored; every artifact hashed |
| Adapter boundaries | CAD / physics / motion / fab behind adapters |
| Safety paths locked | e-stop, torque limits, collision-stop, auth are not agent-writable |

## Where to go next

- [Studio](studio.md) — browser IDE
- [Assemblies](assemblies.md) — parts, mates, drives
- [MCP design](mcp-design.md) — agent tools
- [Module map](module-map.md) — code layout
