# SPDX-License-Identifier: Apache-2.0
"""The place as a MuJoCo scene, made by the same code that draws it. Needs Node 18 or later."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .drawing import drawing
from .place import Place

WEB = Path(__file__).resolve().parent / "web"
SCRIPT = """
globalThis.window = globalThis;
for (const name of ["house-plan.js", "house-things.js", "house-sim.js"]) require("./" + name);
let text = ""; process.stdin.on("data", (part) => { text += part; }).on("end", async () => {
  const { rooms, rows, real } = JSON.parse(text); rooms.real = real;
  const made = await houseSim.save(rooms, rows, { unit: real.unit, high: real.high });
  process.stdout.write(Buffer.from(await made.blob.arrayBuffer()));
});
"""


def simulator(place: Place) -> bytes:
    """A zip with home.xml, its meshes and textures. Units are metres and kilograms, z up."""
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node 18 or later is needed to write a simulator file. "
                           "The viewer can also save one, without Node.")
    made = subprocess.run([node, "-e", SCRIPT], cwd=WEB, input=json.dumps(drawing(place)).encode(),
                          capture_output=True, timeout=600, check=False)
    if made.returncode or not made.stdout.startswith(b"PK"):
        last = made.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no output"]
        raise RuntimeError(f"the simulator file could not be made: {last[0]}")
    return made.stdout
