"""Test harness acknowledgment for direct library calls.

Franklin's verifier gate requires that any process calling verifier functions
has acknowledged the harness instructions (AGENTS.md invariants). For MCP
clients this is done via get_harness_instructions → acknowledge_harness_instructions.
For direct library/test usage, setting FRANKLIN_HARNESS_ACK=1 is the documented
human/test escape hatch (harness_gate.py _ENV_ACK).

This conftest ensures the test suite runs with the gate acknowledged, so that
tests exercising verify(), replay_design_transcript(), etc. do not fail with
'harness_orientation_required' when run via `pytest` without an explicit env.
"""

import os
import re
from importlib import metadata
from pathlib import Path

from physical_agent.harness_gate import harness_instructions_payload

# The contract's own hash, read from the contract. A literal "1" no longer
# counts anywhere, deliberately.
os.environ.setdefault(
    "FRANKLIN_HARNESS_ACK",
    harness_instructions_payload()["content_sha256"][:16],
)


def _mujoco_mismatch() -> str:
    """Name a MuJoCo that is not the pinned one, or return nothing.

    Replay, beam and path-planning baselines compare exact floating point, and
    another MuJoCo release fails them in ways that look like broken code.
    """

    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    pinned = re.search(r'"mujoco==([\d.]+)"', project.read_text(encoding="utf-8"))
    try:
        installed = metadata.version("mujoco")
    except metadata.PackageNotFoundError:
        return ""
    if pinned is None or installed == pinned.group(1):
        return ""
    return (
        f"MuJoCo {installed} is installed but this project pins {pinned.group(1)}: "
        "simulation tests will fail for that reason alone. Run scripts/verify-local.sh."
    )


def pytest_terminal_summary(terminalreporter) -> None:
    mismatch = _mujoco_mismatch()
    if mismatch:
        terminalreporter.write_line(f"WARNING: {mismatch}", yellow=True)
