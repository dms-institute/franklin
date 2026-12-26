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
from franklin_environments.server import FILES, WEB, latest, make  # noqa: E402


@pytest.fixture(scope="module")
def server():
    server = make(load(examples()["house"]), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.RequestHandlerClass.access.stop()
    server.shutdown()
    server.server_close()


def caller(port):
    def call(method, path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        given = {"Content-Type": "application/json"} if body is not None else {}
        link.request(method, path, body, given | {
            key.replace("_", "-"): value for key, value in headers.items()})
        answer = link.getresponse()
        data = answer.read()
        link.close()
        return answer, data

    return call


@pytest.fixture(scope="module")
def ask(server):
    return caller(server.server_address[1])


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


def test_a_phone_needs_the_code(server, ask):
    access = server.RequestHandlerClass.access
    assert json.loads(ask("GET", "/api/phone")[1])["addresses"] == []
    # An address in front of this computer passes requests on from this computer itself.
    proxied = {"Host": "pc.example.ts.net", "X_Forwarded_For": "100.64.0.9"}
    assert ask("GET", "/", **proxied)[0].status == 403
    for bad in ("http://pc.example.ts.net", "https://pc/x", "https://a b", "pc"):
        assert ask("POST", "/api/phone", json.dumps({"address": bad}))[0].status == 400
    told = json.loads(ask("POST", "/api/phone", json.dumps(
        {"address": "https://pc.example.ts.net/"}))[1])
    assert told["addresses"][0]["secure"] is True
    assert ask("GET", "/", **proxied)[0].status == 200
    assert ask("GET", "/api/place", **proxied)[0].status == 401
    assert ask("GET", "/api/place", X_Franklin_Code="wrong", **proxied)[0].status == 401
    good = proxied | {"X_Franklin_Code": told["code"]}
    assert ask("GET", "/api/place", **good)[0].status == 200
    assert ask("GET", "/api/place", Origin="https://pc.example.ts.net", **good)[0].status == 200
    assert ask("GET", "/api/place", Origin="https://evil.example", **good)[0].status == 403
    # The phone cannot open the door to others, nor can a request passed on under a local name.
    assert ask("GET", "/api/phone", **good)[0].status == 403
    assert ask("POST", "/api/phone", '{"on": true}', **good)[0].status == 403
    port = server.server_address[1]
    assert ask("GET", "/api/phone", Host=f"localhost:{port}",
               X_Forwarded_For="100.64.0.9")[0].status == 403
    # A new code ends every earlier invitation.
    access.stop()
    assert ask("GET", "/api/place", **good)[0].status == 401
    access.away.clear()


def test_the_local_network_is_open_only_while_the_owner_wants(server, ask):
    access = server.RequestHandlerClass.access
    told = json.loads(ask("POST", "/api/phone", '{"on": true}')[1])
    assert told["on"] is True
    port = access.shared.server_address[1]
    outside = caller(port)
    access.away[f"192.168.7.7:{port}"] = f"http://192.168.7.7:{port}"
    assert outside("GET", "/api/place", Host=f"192.168.7.7:{port}")[0].status == 401
    assert outside("GET", "/api/place", Host=f"192.168.7.7:{port}",
                   X_Franklin_Code=told["code"])[0].status == 200
    assert outside("GET", "/api/place", Host="evil.example")[0].status == 403
    assert json.loads(ask("POST", "/api/phone", '{"on": false}')[1])["on"] is False
    with pytest.raises(OSError):
        outside("GET", "/")


def test_the_square_code_holds_the_link(server):
    cv2, np = pytest.importorskip("cv2"), pytest.importorskip("numpy")
    from franklin_environments.server import _square

    link = "https://pc.example.ts.net/#code=abcdefghjkmn"
    size, path = _square(link).split(" ", 1)
    image = np.full((int(size) + 8,) * 2, 255, np.uint8)
    for x, y in re.findall(r"M(\d+) (\d+)h1v1h-1z", path):
        image[int(y) + 4, int(x) + 4] = 0
    image = cv2.resize(image, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST)
    assert cv2.QRCodeDetector().detectAndDecode(image)[0] == link


def test_a_scan_goes_through_its_steps(ask):
    cv2, np = pytest.importorskip("cv2"), pytest.importorskip("numpy")
    from franklin_environments.scan import _CODES

    def post(path, **body):
        return json.loads(ask("POST", path, json.dumps(body))[1])

    sheets = json.loads(ask("GET", "/api/scan/sheets?first=180&count=2")[1])
    assert [one["floor"] for one in sheets] == [False, True]
    assert ask("GET", "/api/scan/sheets?first=0")[0].status == 400
    assert ask("GET", "/api/scan/sheets?first=x")[0].status == 400
    assert post("/api/scan", rooms=[{"id": "a", "name": "A"}])["rooms"][0]["photos"] == 0
    image = np.full((720, 960), 255, np.uint8)
    image[200:500, 300:600] = cv2.aruco.generateImageMarker(_CODES, 9, 300)
    jpeg = cv2.imencode(".jpg", image)[1].tobytes()
    assert ask("POST", "/api/scan/photo?room=a", jpeg)[0].status == 400  # Not sent as a picture.
    answer, data = ask("POST", "/api/scan/photo?room=a", jpeg, Content_Type="image/jpeg")
    made = json.loads(data)
    assert answer.status == 200 and made["sheets"][0]["id"] == 9
    assert ask("GET", f"/api/scan/photo/{made['photo']}")[1] == jpeg
    post("/api/scan/solve")
    for _ in range(200):
        if not (state := json.loads(ask("GET", "/api/scan")[1]))["working"]:
            break
        threading.Event().wait(0.1)
    assert state["answered"]
    found = json.loads(ask("GET", "/api/scan/answer")[1])
    assert found["place"] is None and found["notes"]
    assert post("/api/scan/clear")["photos"] == []
    assert ask("GET", f"/api/scan/photo/{made['photo']}")[0].status == 404


def test_a_folder_keeps_the_code_and_places(tmp_path, ask):
    place = load(examples()["workshop"]).as_dict()
    assert ask("POST", "/api/place", json.dumps(place))[0].status == 400  # No folder was given.
    assert json.loads(ask("GET", "/api/place")[1])["keeps"] is False
    folder = tmp_path / "kept"
    server = make(load(examples()["house"]), 0, folder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        access, call = server.RequestHandlerClass.access, caller(server.server_address[1])
        assert (folder / "code").stat().st_mode & 0o777 == 0o600
        assert folder.stat().st_mode & 0o777 == 0o700
        assert call("POST", "/api/place", "{}")[0].status == 400
        for name in ("First", "Second"):
            assert call("POST", "/api/place", json.dumps(place | {"name": name}))[0].status == 200
        told = json.loads(call("GET", "/api/place")[1])
        assert told["keeps"] is True and told["place"]["name"] == "Second"
        files = sorted(folder.glob("place-*.json"))
        assert [load(path).name for path in files] == ["First", "Second"]
        # Another start has the same code and opens the newest place that can be read.
        access.stop(renew=False)
        assert make(load(examples()["house"]), 0, folder).RequestHandlerClass.access.code \
            == access.code
        files[1].write_text("{")
        assert latest(folder).name == "First"
        old = access.code
        access.stop()
        assert (folder / "code").read_text().strip() == access.code != old
    finally:
        server.shutdown()
        server.server_close()


def test_visitors_to_an_open_address_are_kept_apart(tmp_path):
    cv2, np = pytest.importorskip("cv2"), pytest.importorskip("numpy")
    from franklin_environments.scan import _CODES
    from franklin_environments.server import Guests

    server = make(load(examples()["workshop"]), 0, tmp_path / "kept")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    access, call = server.RequestHandlerClass.access, caller(server.server_address[1])
    access.name("https://places.example.org", anyone=True)
    came = {"Host": "places.example.org", "X_Forwarded_For": "203.0.113.5"}
    one, two = ({**came, "X_Franklin_Visitor": letter * 40} for letter in "ab")
    try:
        told = json.loads(call("GET", "/api/place", **came)[1])
        assert told["guest"] is True and told["keeps"] is False
        assert told["place"]["name"] == load(examples()["house"]).name  # Not the owner's place.
        for path, body in (("/api/place", told["place"]), ("/api/rules", {}), ("/api/phone", {})):
            assert call("POST", path, json.dumps(body), **one)[0].status == 403
        assert call("GET", "/api/phone", **one)[0].status == 403
        assert call("GET", "/api/place", Origin="https://evil.example", **one)[0].status == 403
        assert call("GET", "/api/scan", **came)[0].status == 400  # No visitor was named.
        assert call("POST", "/api/view", "{}", Content_Length="1000001", **one)[0].status == 400
        image = np.full((720, 960), 255, np.uint8)
        image[200:500, 300:600] = cv2.aruco.generateImageMarker(_CODES, 9, 300)
        jpeg = cv2.imencode(".jpg", image)[1].tobytes()
        answer, data = call("POST", "/api/scan/photo?room=auto", jpeg,
                            Content_Type="image/jpeg", **one)
        photo = json.loads(data)["photo"]
        assert answer.status == 200
        assert call("GET", f"/api/scan/photo/{photo}", **one)[1] == jpeg
        assert call("GET", f"/api/scan/photo/{photo}", **two)[0].status == 404
        assert json.loads(call("GET", "/api/scan", **two)[1])["photos"] == []
        assert json.loads(call("GET", "/api/scan")[1])["photos"] == []
        # Empty scans give way to new visitors, one with pictures does not.
        for n in range(Guests.MOST + 3):
            assert call("GET", "/api/scan", X_Franklin_Visitor=f"{n:040}", **came)[0].status == 200
        assert len(access.guests.scans) == Guests.MOST
        assert len(json.loads(call("GET", "/api/scan", **one)[1])["photos"]) == 1
        for held in access.guests.scans.values():
            held[1] -= Guests.IDLE_S + 1
        access.guests.sweep()
        assert access.guests.scans == {}
    finally:
        server.shutdown()
        server.server_close()
