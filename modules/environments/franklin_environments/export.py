# SPDX-License-Identifier: Apache-2.0
"""The place as a MuJoCo scene, made by the same code that draws it. Needs Node 18 or later."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .drawing import drawings, main_level
from .place import Place

if TYPE_CHECKING:
    from .memory import Memory

GUESS_KG_M3 = 250.0  # For things whose weight nobody gave. Each such weight is listed.
WEB = Path(__file__).resolve().parent / "web"
SCRIPT = """
globalThis.window = globalThis;
for (const name of ["house-plan.js", "house-things.js", "house-sim.js"]) require("./" + name);
let text = ""; process.stdin.on("data", (part) => { text += part; }).on("end", async () => {
  const levels = JSON.parse(text); for (const one of levels) one.rooms.real = one.real;
  const made = await houseSim.tall(levels);
  process.stdout.write(Buffer.from(await made.blob.arrayBuffer()));
});
"""


def simulator(place: Place, memory: Memory | None = None, now: float | None = None) -> bytes:
    """A zip with home.xml, its meshes and textures. Units are metres and kilograms, z up.

    With a memory, furniture stands where it was last seen, and the loose things are in it as
    boxes that can be pushed and lifted. The zip then lists what is in someone's home, so keep it
    private. loose.json says which sizes and weights are guesses."""
    if memory is None:
        return _scene(place)
    return _with_things(_scene(memory.place_now(now)), memory, now)


def _with_things(packed: bytes, memory: Memory, now: float | None) -> bytes:
    bodies, spots, told = [], [], []
    for thing in memory.loose(now):
        if thing["status"] in ("gone", "never seen") or thing["on"] == "robot":
            told.append({"id": thing["id"], "left_out": thing["status"]})
            continue
        size = thing["size"] or [0.1, 0.1, 0.1]
        weight = thing["facts"].get("weight_kg", {}).get("value")
        mass = weight or max(0.01, round(GUESS_KG_M3 * size[0] * size[1] * size[2], 3))
        x, y, z = thing["position"]
        w, a, b, c = thing["rotation"] or (1, 0, 0, 0)
        spot = f"{x:.4f} {-z:.4f} {y + 0.002:.4f} {w:.5f} {a:.5f} {-c:.5f} {b:.5f}"
        color = " ".join(f"{v / 255:.3f}" for v in thing["tone"] or (150, 155, 165))
        bodies.append(
            f'    <body name="seen-{thing["id"]}" pos="{" ".join(spot.split()[:3])}" '
            f'quat="{" ".join(spot.split()[3:])}" childclass="loose">\n'
            f'      <freejoint name="seen-{thing["id"]}"/>\n'
            f'      <geom type="box" group="2" size="{size[0] / 2:.4f} {size[2] / 2:.4f} '
            f'{size[1] / 2:.4f}" mass="{mass:g}" rgba="{color} 1"/>\n    </body>\n')
        spots.append(spot)
        told.append({"id": thing["id"], "body": f"seen-{thing['id']}", "kind": thing["kind"],
                     "name": thing["name"], "last_seen": thing["last_seen"],
                     "certainty": thing["certainty"], "mass_kg": mass,
                     "guessed": [name for name, known in (
                         ("size", thing["size"]), ("mass_kg", weight),
                         ("rotation", thing["rotation"]), ("color", thing["tone"])) if not known]
                     + ["shape: a plain box", "friction"]})
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(packed)) as old, zipfile.ZipFile(
            out, "w", zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            data: Any = old.read(name)
            if name == "home.xml":
                text = data.decode()
                body = text.rindex("  </worldbody>")
                more = "".join(" " + spot for spot in spots) + chr(34)
                data = (text[:body] + "".join(bodies) + re.sub(
                    r'(<key name="[^"]*" qpos="[^"]*)"', lambda key, more=more: key[1] + more,
                    text[body:])).encode()
            elif name == "README.txt":
                data = data.decode().replace("No belongings are included.", (
                    "This file lists belongings, where a camera or a person last saw them: the "
                    "bodies named seen-..., as plain boxes. loose.json says what about them is a "
                    "guess. Keep this file private.")).encode()
            new.writestr(name, data)
        new.writestr("loose.json", json.dumps({"physical_validation": False, "things": told},
                                              indent=1) + "\n")
    return out.getvalue()


def stack(place: Place) -> list[dict[str, Any]]:
    """The levels as the drawing code takes them, the one with the entrance first."""
    main = main_level(place)
    return [one["drawing"] | {"name": one["name"], "y": one["y"],
                              "first": f"level{one['level']}".replace("-", "b")}
            for one in sorted(drawings(place), key=lambda one: one["level"] != main)]


def _scene(place: Place) -> bytes:
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node 18 or later is needed to write a simulator file. "
                           "The viewer can also save one, without Node.")
    made = subprocess.run([node, "-e", SCRIPT], cwd=WEB, input=json.dumps(stack(place)).encode(),
                          capture_output=True, timeout=600, check=False)
    if made.returncode or not made.stdout.startswith(b"PK"):
        last = made.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no output"]
        raise RuntimeError(f"the simulator file could not be made: {last[0]}")
    return made.stdout
