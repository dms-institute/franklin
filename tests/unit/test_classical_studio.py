from __future__ import annotations

import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from physical_agent.hardware.app import run_studio


def test_classical_studio_page_and_solvers(tmp_path):
    studio = run_studio(tmp_path, port=0, open_browser=False, block=False, empty=True)
    server = studio["server"]
    base = studio["url"].rstrip("/")

    def post(mode, data):
        request = Request(
            f"{base}/api/classical/{mode}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        return urlopen(request, timeout=5)

    try:
        with urlopen(base + "/studio", timeout=5) as page:
            assert b"Classical solvers" in page.read()
        with urlopen(base + "/classical", timeout=5) as page:
            classical = page.read()
            assert b"/static/classical/workbench.mjs" in classical
            assert b'href="/classical/vehicles"' in classical
        with urlopen(base + "/auto", timeout=5) as page:
            assert b'href="/auto/design"' in page.read()
        with urlopen(base + "/auto/design", timeout=5) as page:
            auto_design = page.read()
            assert b"/static/classical/vehicles.mjs" in auto_design
        with urlopen(base + "/classical/vehicles", timeout=5) as page:
            assert page.read() == auto_design
        with urlopen(base + "/static/classical/vehicles.mjs", timeout=5) as script:
            assert b"export function estimateVehicle" in script.read()
        for mode in ("vacuum", "rotor"):
            with urlopen(f"{base}/static/classical/{mode}.json", timeout=5) as example:
                inputs = example.read()
            with post(mode, inputs) as response:
                report = json.load(response)
            assert report["physical_validation"] is False
            if mode == "vacuum":
                assert report["stop_reason"] == "schedule_complete"
                blower = report["trace"][-1]["dc"]["branches"][0]
                assert blower["wire_temperature_c"] > 22
                assert blower["isolated_dc_flux_density_t"] > 0
            else:
                assert report["volume_flow_m3_s"] > 0
                assert report["shaft_power_required_w"] > 0
        with pytest.raises(HTTPError) as invalid:
            post("rotor", b"{}")
        assert invalid.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
