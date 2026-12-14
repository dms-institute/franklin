from __future__ import annotations

import json
from urllib.request import Request, urlopen

from physical_agent.hardware.app import run_studio


def _post(url: str, payload: dict) -> dict:
    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=5) as res:
        return json.load(res)


def test_drones_print_auto_mount_shared_workbench_hud(tmp_path):
    studio = run_studio(tmp_path, port=0, open_browser=False, block=False, empty=True)
    server = studio["server"]
    try:
        base = studio["url"].rstrip("/")

        # Shared Studio HUD static assets are served with valid content types
        with urlopen(base + "/static/studio/workbench-hud.css", timeout=5) as res:
            css = res.read().decode("utf-8")
            assert "text/css" in res.headers["Content-Type"]
            assert ".fr-ai-rail" in css
            assert ".fr-validation-strip" in css

        with urlopen(base + "/static/studio/workbench-hud.mjs", timeout=5) as res:
            js = res.read().decode("utf-8")
            assert "javascript" in res.headers["Content-Type"]
            assert "FranklinScene3D" in js
            assert "mountFranklinWorkbenchHUD" in js
            assert "/api/ai-mode/chat" in js
            assert "/api/proposal-ghost" in js
            assert "/api/proposal-apply" in js

        # /drones, /print, and /auto all load the shared HUD CSS and JS
        for route in ("/drones", "/print", "/auto"):
            with urlopen(base + route, timeout=5) as res:
                html = res.read().decode("utf-8")
                assert "/static/studio/workbench-hud.css" in html

        with urlopen(base + "/static/drones/workspace.mjs", timeout=5) as res:
            assert b"mountFranklinWorkbenchHUD" in res.read()

        with urlopen(base + "/static/parts/app.js", timeout=5) as res:
            assert b"mountFranklinWorkbenchHUD" in res.read()

        with urlopen(base + "/static/parts/roadmap-panels.js", timeout=5) as res:
            js_panels = res.read().decode("utf-8")
            assert "mountAutoDiagnosticsPanel" in js_panels
            assert "mountPrintCatalogPanel" in js_panels

        with urlopen(base + "/static/site/manifest.webmanifest", timeout=5) as res:
            manifest = json.load(res)
            assert manifest["short_name"] == "Franklin"

        # Roadmap API endpoints respond deterministically with physical_validation=False
        diag = _post(base + "/api/auto/diagnose", {"component_category": "door_handle_egress"})
        assert diag["safety_referral_required"] is True
        assert diag["physical_validation"] is False

        roller = _post(base + "/api/learn/roller-check", {})
        assert roller["initial"]["valid"] is False
        assert roller["replanned"]["valid"] is True
        assert roller["replanned"]["reverse_removal_valid"] is True

        care = _post(base + "/api/care/variants", {})
        assert len(care["fork_variants"]) == 3
        assert care["physical_validation"] is False

        media = _post(
            base + "/api/media/revision-bundle",
            {"design_id": "clip-1", "title": "Trim Clip", "revision_sha256": "abc123"},
        )
        assert len(media["deliverables"]) == 9
        assert media["physical_validation"] is False

        wren = _post(
            base + "/api/robotics/wren4-audit",
            {"lines": [{"part_id": "kit", "category": "all", "unit_cost_usd": 145.0}]},
        )
        assert wren["within_target_band"] is True
        assert wren["physical_validation"] is False

        col = _post(
            base + "/api/print/collections/bundle",
            {
                "collection_id": "outdoors",
                "title": "Outdoors",
                "entries": [
                    {
                        "design_id": "buckle",
                        "title": "Buckle",
                        "category": "outdoors",
                        "revision_sha256": "r1",
                    }
                ],
            },
        )
        assert col["included_design_ids"] == ["buckle"]
        assert col["requires_login"] is False
    finally:
        server.shutdown()
        server.server_close()
