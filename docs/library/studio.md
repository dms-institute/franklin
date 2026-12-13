# Studio

Studio is the browser Physical IDE. **Run it locally.** Default URL:
`http://127.0.0.1:8788/` (CLI: `physical_agent design-studio`).

The public site is the same workbench with `FRANKLIN_STUDIO_PROFILE=demo` on
one small VM: brochure and a capacity-capped click-around, not the product.
A paid cloud kernel is not offered yet. See [Install](install.md) and
`docs/plans/hosted-studio-webapp.md` (demo topology only).

## Layout

| Region | Role |
|--------|------|
| Top bar | File, Edit, View, Analyse, Settings, Help; Design · Simulate · Build · **AI** (opt-in) |
| Left drawer | Catalogue / Project domains — or AI chat when AI mode is on |
| Center | WebGL viewport (assembly + optional ghosts) |
| Right inspector | Selection, properties, requirements, AI proposal preview, verifiers |
| Bottom | Timeline, validation, AI activity transcripts, system graph, terminal |

Default landing remains Design / Simulate / Build. **AI mode** is opt-in:
header **Design | Simulate | Build | AI** (also Help → AI mode). Chat left,
viewer right; Apply stays digest-gated. **Propose** and **Build from goal**
run without an LLM key; commentary needs `FRANKLIN_LLM_*`. **Build from goal**
runs prompt→Part-0 `fab_ready` on the server and shows typed pass/blocked
causes without greenwashing missing evidence.

## Primary workflows

1. **Open sample** — File → Open Sample → pick a machine or fixture
2. **Edit** — place, mate, drive, set requirements from UI or AI proposals
3. **Build from goal** — AI mode → prose goal → Part-0 fab_ready status → Apply
4. **Verify** — Design menu / inspector runs `check_*` and shows pass/fail evidence
5. **Campaign** — Tools → Design Campaign for multi-checkpoint agent loops
6. **Export** — STEP / STL / save design / transcript

## Docs library

Help → Documentation (or **Docs**) opens this library at `/reference`. Each page is a markdown file under `docs/library/`.

There is no public `/research` notes board. Essays belong with papers. Interactive AI research is `/neural-field`, public on the PhysIDE demo.

## Related

- [Catalogue](catalogue.md) — parts browser
- [Projects](projects.md) — multi-document projects
- [Proposals](proposals.md) — AI edit proposals
- [Theme](theme.md) — appearance
