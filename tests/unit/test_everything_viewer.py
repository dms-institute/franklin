"""The scale catalog serves model results without replacing the editor session."""

import json
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, build_opener

import pytest

from physical_agent.hardware.app import run_studio


def test_everything_catalog_and_preview_are_read_only(tmp_path):
    server = run_studio(tmp_path, port=0, block=False, open_browser=False, empty=True)
    base = server["url"].rstrip("/")
    browser = build_opener(HTTPCookieProcessor(CookieJar()))

    def get(route):
        with browser.open(base + route, timeout=5) as response:
            return json.load(response)

    try:
        before = get("/api/scene")
        catalog = get("/api/everything")["models"]
        assert len(catalog) == 16
        assert {item["domain"] for item in catalog} == {"Classical", "Bio", "Nano"}
        for item in catalog:
            model = get(f"/api/everything?model={item['id']}")
            assert model["extent_m"] > 0
            assert model["band"] == item["band"]
            assert model["scene"]["instances"] or model["charts"]

        default = get("/api/everything?model=rotor")
        heavier = get("/api/everything?model=rotor&value=0.45")
        assert heavier["charts"][0]["bars"][0][1] > default["charts"][0]["bars"][0][1]
        assert (
            get("/api/everything?model=cell&value=6")["extent_m"]
            > get("/api/everything?model=cell&value=0")["extent_m"]
        )
        for model, status in [("invalid", 404), ("cell&value=0.5", 400), ("rotor&value=-1", 400)]:
            with pytest.raises(HTTPError) as error:
                get("/api/everything?model=" + model)
            assert error.value.code == status
        assert get("/api/scene") == before
    finally:
        server["server"].shutdown()
        server["server"].server_close()


def test_everything_ask_chains_nano_bio_and_materials(tmp_path):
    from urllib.parse import quote

    server = run_studio(tmp_path, port=0, block=False, open_browser=False, empty=True)
    base = server["url"].rstrip("/")
    browser = build_opener(HTTPCookieProcessor(CookieJar()))
    try:
        goal = "nanobot biocompatibility 50 nm iron oxide coated in silicone magnetic 30 min 0.1 mg/mL"
        with browser.open(base + "/api/everything/ask?goal=" + quote(goal), timeout=10) as r:
            answer = json.load(r)
        assert answer["workflow"] == "nanobot_biocompatibility"
        assert {"Nano", "Bio", "Materials"} <= set(answer["domains"])
        assert answer["inputs"]["coating"] == "silicone"
        assert answer["ok"] is True
        hot = goal.replace("0.1 mg/mL", "5 mg/mL")
        with browser.open(base + "/api/everything/ask?goal=" + quote(hot), timeout=10) as r:
            assert json.load(r)["ok"] is False
        with pytest.raises(HTTPError) as missing:
            browser.open(base + "/api/everything/ask?goal=bake+a+cake", timeout=10)
        assert missing.value.code == 404
    finally:
        server["server"].shutdown()
        server["server"].server_close()
