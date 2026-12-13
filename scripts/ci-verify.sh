#!/usr/bin/env bash
# Run from a clean checkout or an activated development environment.
# Setup (Python 3.12+, Node.js installed):
#   python -m pip install -e '.[dev,agent,cad,simulation,nano,bio,neuro,interface]'
# Usage: bash scripts/ci-verify.sh
# This is verification only: no deployment, credentials, or hardware actuation.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
python -c 'import sys; assert sys.version_info >= (3, 12), "Python 3.12+ is required"'
command -v node >/dev/null || { echo "Node.js is required for drone geometry tests" >&2; exit 1; }
python -m physical_agent --help
python -m pytest "$@"
