"""The scale catalog serves model results without replacing the editor session."""

import json
import re
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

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
            photo = model["photo"]
            assert photo.get("object") or photo["parts"]
            assert "tris" not in json.dumps(photo)  # Exact solids only.
            for part in photo.get("parts", []):
                assert part["mat"] in photo["materials"]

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
        assert answer["photo"]["parts"]
        assert "illustrative" in answer["note"]
        hot = goal.replace("0.1 mg/mL", "5 mg/mL")
        with browser.open(base + "/api/everything/ask?goal=" + quote(hot), timeout=10) as r:
            assert json.load(r)["ok"] is False
        with pytest.raises(HTTPError) as missing:
            browser.open(base + "/api/everything/ask?goal=bake+a+cake", timeout=10)
        assert missing.value.code == 404
    finally:
        server["server"].shutdown()
        server["server"].server_close()


def test_everything_module_filter(tmp_path):
    server = run_studio(tmp_path, port=0, block=False, open_browser=False, empty=True)
    base = server["url"].rstrip("/")
    browser = build_opener(HTTPCookieProcessor(CookieJar()))

    def get(route):
        with browser.open(base + route, timeout=5) as response:
            return json.load(response)

    try:
        everything = get("/api/everything")
        assert everything["module"] == "everything"
        assert everything["modules"] == ["everything", "classical", "bio", "nano", "neuro",
                                         "interface"]
        for module, label in [("classical", "Classical"), ("bio", "Bio"), ("nano", "Nano")]:
            scoped = get(f"/api/everything?module={module}")
            assert scoped["module"] == module
            assert scoped["models"]
            assert {item["domain"] for item in scoped["models"]} == {label}
        assert {w["id"] for w in get("/api/everything?module=bio")["workflows"]} == {
            "nanobot_biocompatibility"}
        assert get("/api/everything?module=classical")["workflows"] == []
        neuro = get("/api/everything?module=neuro")
        assert neuro["models"] == [] and neuro["workflows"] == []
        assert len(get("/api/everything?module=everything")["models"]) == len(
            everything["models"])
        with pytest.raises(HTTPError) as error:
            get("/api/everything?module=astrology")
        assert error.value.code == 400
    finally:
        server["server"].shutdown()
        server["server"].server_close()


def test_public_site_mode_closes_everything_else(tmp_path, monkeypatch):
    server = run_studio(tmp_path, port=0, block=False, open_browser=False, empty=True)
    base = server["url"].rstrip("/")
    browser = build_opener(HTTPCookieProcessor(CookieJar()))

    def status(route, body=None):
        try:
            data = None if body is None else json.dumps(body).encode()
            request = Request(base + route, data, {"Content-Type": "application/json"})
            with browser.open(request, timeout=10) as response:
                return response.status
        except HTTPError as error:
            return error.code

    try:
        monkeypatch.delenv("FRANKLIN_BROWSER_DESIGN_FILES", raising=False)
        assert status("/print") == 200  # An ordinary Studio stays open.
        monkeypatch.setenv("FRANKLIN_BROWSER_DESIGN_FILES", "1")
        for route in ("/print", "/classical", "/api/everything/latest", "/api/ai-mode/status"):
            assert status(route) == 403, route
        for route in ("/api/save", "/api/ai-mode/chat", "/api/export-step"):
            assert status(route, {}) == 403, route
        with browser.open(base + "/", timeout=10) as response:
            assert response.url.endswith("/studio?view=everything")
            page = response.read().decode()
        for script in re.findall(r'<script src="([^"]+)"', page):
            assert status(script) == 200, script
        for module in ("viewer.mjs", "photo.mjs", "viewer.css"):
            assert status("/static/everything/" + module) == 200
        with browser.open(base + "/api/browser-design", timeout=10) as response:
            design = json.load(response)
        assert status("/api/browser-design", design) == 200
        assert status("/api/browser-design", {"nonsense": 1}) == 400
    finally:
        server["server"].shutdown()
        server["server"].server_close()
