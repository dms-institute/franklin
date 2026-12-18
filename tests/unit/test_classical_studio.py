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
        with urlopen(base + "/modules/auto", timeout=5) as page:
            auto_design = page.read()
            assert b"/static/auto/workspace.mjs" in auto_design
        for alias in ("/auto/design", "/classical/vehicles"):
            with urlopen(base + alias, timeout=5) as page:
                assert page.read() == auto_design
        with urlopen(base + "/static/auto/vehicles.mjs", timeout=5) as script:
            assert b"export function engineRpm" in script.read()
        sweep = {
            "air_density_kg_m3": 1.2,
            "max_airspeed_m_s": 30,
            "configurations": [
                {"drag_coefficient": 0.4, "frontal_area_m2": 2},
                {"drag_coefficient": 0.3, "frontal_area_m2": 2},
            ],
        }
        with post("drag", json.dumps(sweep).encode()) as response:
            report = json.load(response)
        assert report["physical_validation"] is False
        assert len(report["rows"]) == 7
        at_top_speed = report["rows"][-1]
        assert at_top_speed["airspeed_m_s"] == 30
        assert at_top_speed["loads"][0]["drag_n"] == pytest.approx(432)
        assert at_top_speed["loads"][1]["aero_power_w"] == pytest.approx(9720)
        with pytest.raises(HTTPError) as invalid_drag:
            post("drag", b"{}")
        assert invalid_drag.value.code == 400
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


def test_public_auto_hostname_is_scoped(tmp_path):
    studio = run_studio(tmp_path, port=0, open_browser=False, block=False, empty=True)
    server = studio["server"]
    base = studio["url"].rstrip("/")

    def request(path, data=None):
        return urlopen(Request(
            base + path, data=data,
            headers={"Host": "auto.physide.org", "Content-Type": "application/json"},
        ), timeout=5)

    try:
        with request("/") as page:
            assert b"<h1>Franklin Auto</h1>" in page.read()
        with request("/static/auto/vehicles.mjs") as asset:
            assert b"engineRpm" in asset.read()
        for path, data in [("/studio", None), ("/api/studio-update", b"{}"),
                           ("/api/classical/rotor", b"{}")]:
            with pytest.raises(HTTPError) as denied:
                request(path, data)
            assert denied.value.code == 404
        with request("/api/classical/drag", b"""{
            "air_density_kg_m3": 1.2, "max_airspeed_m_s": 20,
            "configurations": [{"drag_coefficient": 0.3, "frontal_area_m2": 2}]
        }""") as response:
            assert json.load(response)["rows"][-1]["loads"][0]["drag_n"] == 144
    finally:
        server.shutdown()
        server.server_close()
