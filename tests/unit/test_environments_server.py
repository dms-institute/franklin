"""The Environments viewer answers this computer's own page and nobody else."""

from __future__ import annotations

import http.client
import json
import re
import sys
import threading
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("scipy")
pytest.importorskip("mujoco")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "environments"))

from franklin_environments import load  # noqa: E402
from franklin_environments.cli import examples  # noqa: E402
from franklin_environments.server import FILES, WEB, make  # noqa: E402


@pytest.fixture(scope="module")
def ask():
    server = make(load(examples()["house"]), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def call(method, path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        given = {"Content-Type": "application/json"} if body is not None else {}
        link.request(method, path, body, given | {
            key.replace("_", "-"): value for key, value in headers.items()})
        answer = link.getresponse()
        data = answer.read()
        link.close()
        return answer, data

    yield call
    server.shutdown()
    server.server_close()


def test_every_file_the_page_asks_for_is_served(ask):
    asked = re.findall(r'(?:src|href)="(/[^"]+)"', (WEB / "index.html").read_text())
    assert set(asked) <= set(FILES)
    for path, (name, _) in FILES.items():
        assert (WEB / name).is_file(), name
        assert ask("GET", path)[0].status == 200


def test_the_page_can_load_nothing_from_elsewhere(ask):
    policy = ask("GET", "/")[0].getheader("Content-Security-Policy")
    assert "default-src 'none'" in policy
    assert "http" not in policy
    page = (WEB / "index.html").read_text()
    assert not re.search(r"<script(?![^>]*src=)", page)


def test_other_sites_are_refused(ask):
    assert ask("GET", "/api/place", Host="evil.example")[0].status == 403
    assert ask("GET", "/api/place", Origin="https://evil.example")[0].status == 403
    assert ask("POST", "/api/view", "{}", Origin="null")[0].status == 403


def test_a_place_is_worked_out_and_nothing_is_kept(ask):
    place = load(examples()["workshop"]).as_dict()
    answer, data = ask("POST", "/api/view", json.dumps(place))
    assert answer.status == 200
    assert json.loads(data)["place"] == json.loads(json.dumps(place))
    first = json.loads(ask("GET", "/api/place")[1])
    assert first["place"]["name"] == load(examples()["house"]).name
    cause = {"place": place, "failed": [place["parts"][-1]["id"]], "working": []}
    assert json.loads(ask("POST", "/api/cause", json.dumps(cause))[1])["suspects"]


def test_bad_requests_get_a_plain_answer(ask):
    for body in ("{", "[]", "{}", "[" * 100_000):
        answer, data = ask("POST", "/api/view", body)
        assert answer.status == 400
        assert json.loads(data)["error"]
    assert ask("POST", "/api/view", "a=1", Content_Type="text/plain")[0].status == 400
    assert ask("GET", "/../place.py")[0].status == 404
    assert ask("GET", "/api/examples/../../place")[0].status == 404
