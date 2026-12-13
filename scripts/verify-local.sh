#!/usr/bin/env bash
# Independent test gate; run from a disposable checkout, not production.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="src:modules/nano:modules/bio:modules/neuro:modules/interface"
bash scripts/check-hosting-policy.sh
bash -n scripts/deploy-physide.sh
uv sync --locked --all-extras
runner=()
if command -v xvfb-run >/dev/null; then runner=(xvfb-run -a); fi
"${runner[@]}" .venv/bin/python -m pytest
.venv/bin/python -m physical_agent --help
