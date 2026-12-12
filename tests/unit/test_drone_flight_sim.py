"""Run the same simulator checks in Franklin's ordinary pytest CI."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node required for flight simulator")
def test_drone_flight_simulator():
    root = Path(__file__).resolve().parents[2]
    subprocess.run(
        ["node", str(root / "tests/unit/drone_flight_sim.mjs")],
        cwd=root, check=True, timeout=30,
    )
