# Install and first run

The product is this checkout. Design Studio is a browser UI; the kernel
(verifiers, MuJoCo, optional LLM) runs on the same machine. That is the same
shape as Jupyter or ComfyUI — not a cloud CAD.

[`https://physide.org`](https://physide.org) is a limited public demo of the
same code. Do not use it for realtime simulation or a useful AI loop. A paid
hosted kernel is not offered yet.

## Requirements

- Python ≥ 3.12
- Local checkout of this repository

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
# optional extras as needed:
# pip install -e '.[agent,cad,simulation]'
```

Entrypoints: `pa`, `franklin-mcp`, and `python3 -m physical_agent`.

## Smoke checks

```bash
pytest
python3 -m physical_agent --help
python3 -m physical_agent design-studio
```

Studio defaults to `http://127.0.0.1:8788/`. MCP: start `franklin-mcp` (or Make target `franklin-mcp-http`) and point your client at that server.

## Config

Optional YAML via `--config` under `configs/`. Safety and allowlists: see `SECURITY.md` and [Invariants](invariants.md).
