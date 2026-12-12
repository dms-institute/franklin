"""Routes added for Jarvis: a PNG of the current design, and a local-only link that joins
Jarvis's session."""
import http.client
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from PIL import Image

from physical_agent.harness_gate import get_and_acknowledge

get_and_acknowledge(echo=False)

from physical_agent.hardware.app import run_studio  # noqa: E402


class _Studio:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        info = run_studio(self.tmp.name, port=0, block=False, open_browser=False, empty=True)
        self.server, self.port = info["server"], info["port"]

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, cookie=None, host=None, extra=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        headers = {"Host": host or f"127.0.0.1:{self.port}", **(extra or {})}
        if cookie:
            headers["Cookie"] = cookie
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        return resp, payload

    def sid_cookie(self):
        resp, _ = self.request("GET", "/api/session")
        raw = resp.getheader("Set-Cookie") or ""
        return raw.split(";", 1)[0]


class ThumbnailTests(unittest.TestCase):
    def setUp(self):
        self.studio = _Studio()

    def tearDown(self):
        self.studio.close()

    def test_thumbnail_is_png(self):
        cookie = self.studio.sid_cookie()
        resp, _ = self.studio.request(
            "POST", "/api/load-sample", {"name": "robot-arm"}, cookie=cookie
        )
        self.assertEqual(resp.status, 200)
        resp, body = self.studio.request("GET", "/api/thumbnail?size=300", cookie=cookie)
        self.assertEqual(resp.status, 200)
        self.assertTrue(body.startswith(b"\x89PNG"))
        self.assertEqual(Image.open(io.BytesIO(body)).size[0], 300)

    def test_thumbnail_size_is_clamped(self):
        cookie = self.studio.sid_cookie()
        self.studio.request("POST", "/api/load-sample", {"name": "chair"}, cookie=cookie)
        for asked, width in (("5", 128), ("99999", 1024)):
            resp, body = self.studio.request("GET", f"/api/thumbnail?size={asked}", cookie=cookie)
            self.assertEqual(resp.status, 200, asked)
            self.assertEqual(Image.open(io.BytesIO(body)).size[0], width, asked)


class JarvisRouteTests(unittest.TestCase):
    def setUp(self):
        self.studio = _Studio()

    def tearDown(self):
        self.studio.close()

    def test_jarvis_route_needs_flag(self):
        with mock.patch.dict(os.environ, {"FRANKLIN_JARVIS": "", "FRANKLIN_JARVIS_SID": "abc123"}):
            resp, _ = self.studio.request("GET", "/jarvis")
        self.assertEqual(resp.status, 404)

    def test_jarvis_route_joins_session(self):
        with mock.patch.dict(os.environ, {"FRANKLIN_JARVIS": "1", "FRANKLIN_JARVIS_SID": "abc123"}):
            resp, _ = self.studio.request("GET", "/jarvis")
        self.assertEqual(resp.status, 302)
        self.assertEqual(resp.getheader("Location"), "/studio?watch=1")
        self.assertIn("franklin_sid=abc123", resp.getheader("Set-Cookie") or "")
        cookie = "franklin_sid=abc123"
        self.studio.request("POST", "/api/load-sample", {"name": "robot-arm"}, cookie=cookie)
        resp, body = self.studio.request("GET", "/api/scene", cookie=cookie)
        self.assertFalse(json.loads(body)["empty"])

    def test_jarvis_route_reads_sid_file(self):
        sid_file = os.path.join(self.studio.tmp.name, ".studio", "jarvis-sid")
        os.makedirs(os.path.dirname(sid_file), exist_ok=True)
        with open(sid_file, "w", encoding="utf-8") as f:
            f.write("filesid9\n")
        with mock.patch.dict(os.environ, {"FRANKLIN_JARVIS": "1", "FRANKLIN_JARVIS_SID": ""}):
            resp, _ = self.studio.request("GET", "/jarvis")
        self.assertEqual(resp.status, 302)
        self.assertIn("franklin_sid=filesid9", resp.getheader("Set-Cookie") or "")

    def test_jarvis_route_refuses_proxied_requests(self):
        # A tunnel or reverse proxy that rewrites Host to 127.0.0.1 still adds these; a local
        # browser never does.
        env = {"FRANKLIN_JARVIS": "1", "FRANKLIN_JARVIS_SID": "abc123"}
        for header in ("X-Forwarded-For", "Forwarded", "X-Real-IP", "CF-Connecting-IP", "CF-Ray",
                       "X-Forwarded-Host", "Via"):
            with mock.patch.dict(os.environ, env):
                resp, _ = self.studio.request("GET", "/jarvis", extra={header: "203.0.113.9"})
            self.assertEqual(resp.status, 404, header)

    def test_jarvis_route_refuses_public_host(self):
        with mock.patch.dict(os.environ, {"FRANKLIN_JARVIS": "1", "FRANKLIN_JARVIS_SID": "abc123"}):
            resp, _ = self.studio.request("GET", "/jarvis", host="physide.org")
        self.assertEqual(resp.status, 404)


if __name__ == "__main__":
    unittest.main()
