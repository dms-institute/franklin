import shutil
import subprocess
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest

from physical_agent.hardware.app import run_studio


def test_parts_routes_and_modules(tmp_path):
    studio = run_studio(tmp_path, port=0, open_browser=False, block=False, empty=True)
    server = studio["server"]
    try:
        base = studio["url"].rstrip("/")
        for route in ("/auto", "/print/"):
            with urlopen(base + route, timeout=5) as page:
                assert b"/static/parts/app.js" in page.read()
        for name in ("app.js", "geometry.js", "zip.js", "view.js", "solid.js", "manifold.js",
                     "scan.js", "library.js", "coachwork.js", "coach.js"):
            with urlopen(base + "/static/parts/" + name, timeout=5) as response:
                assert "javascript" in response.headers["Content-Type"]
        with urlopen(base + "/static/parts/manifold.wasm", timeout=5) as response:
            assert response.read(4) == b"\0asm"
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not shutil.which("node"), reason="JS geometry tests require Node")
def test_meshes_and_plate_round_trip(tmp_path):
    script = Path(__file__).with_name("parts_geometry.mjs")
    subprocess.run(["node", str(script)], cwd=tmp_path, check=True, timeout=20)
    with ZipFile(tmp_path / "plate.3mf") as package:
        assert package.testzip() is None
        assert {"[Content_Types].xml", "_rels/.rels"} <= set(package.namelist())
        model = ElementTree.fromstring(package.read("3D/3dmodel.model"))
    assert model.get("unit") == "millimeter"
    assert len(model.findall(".//{*}item")) == 2
    for obj in model.findall(".//{*}object"):
        points = obj.findall(".//{*}vertex")
        for axis, size in zip("xyz", (90, 40, 12), strict=True):
            values = [float(p.get(axis)) for p in points]
            assert max(values) - min(values) == pytest.approx(size)
