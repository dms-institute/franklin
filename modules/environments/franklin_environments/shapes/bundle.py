"""One self-contained page: the room, its light and the engine, with nothing to fetch.

python -m franklin_environments.shapes.bundle room.json light.bin light.json chore.json out.html
"""

# ruff: noqa: E501  (MuJoCo markup and code templates read better unbroken)
from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
MODULES = ("shapes", "engine", "light", "robot", "world", "app")
START = """
const bytes = Uint8Array.from(atob(LIGHT.bytes), c => c.charCodeAt(0)).buffer;
document.getElementById('list').innerHTML = [...new Map(ROOM.objects.map(o => [o.title, o.made_of]))].map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join('');
app.start({ room: ROOM, light: light.unpack(LIGHT.size, bytes), chore: CHORE, options: window.OPTIONS }).then(s => { window.STATE = s; })
  .catch(e => { document.getElementById('note').textContent = e.message; });
"""


def module(name: str) -> str:
    """A module as a plain function that returns what it exported."""

    text = (HERE / f"{name}.js").read_text()
    text = re.sub(r"^import (\{[^}]*\}) from '\./(\w+)\.js';", r"const \1 = \2;", text, flags=re.M)
    out = re.findall(r"^export (?:async )?(?:const|function|class) (\w+)", text, flags=re.M)
    text = re.sub(r"^export ", "", text, flags=re.M)
    return f"const {name} = (() => {{\n{text}\nreturn {{ {', '.join(out)} }};\n}})();\n"


def page(room: dict, light: bytes, size: dict, chore: dict | None) -> str:
    data = (
        f"const ROOM = {json.dumps(room, separators=(',', ':'))};\n"
        f"const LIGHT = {json.dumps({'size': size['size'], 'bytes': base64.b64encode(light).decode()})};\n"
        f"const CHORE = {json.dumps(chore, separators=(',', ':'))};\n"
    )
    code = '<script type="module">\n' + data + "".join(map(module, MODULES)) + START + "</script>"
    return (HERE / "page.html").read_text().replace("<!--CODE-->", code)


if __name__ == "__main__":
    room_file, light_file, size_file, chore_file, out_file = map(Path, sys.argv[1:6])
    out_file.write_text(
        page(
            json.loads(room_file.read_text()),
            light_file.read_bytes(),
            json.loads(size_file.read_text()),
            json.loads(chore_file.read_text()),
        )
    )
    print(out_file, out_file.stat().st_size)
