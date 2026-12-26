# SPDX-License-Identifier: Apache-2.0
"""The viewer's server. It listens on this computer only and never writes a file."""

from __future__ import annotations

import gzip
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from physical_agent.harness_gate import acknowledge_harness, harness_instructions_payload

from .drawing import drawing
from .place import KINDS, Place, load, parse
from .report import report
from .systems import find_cause

WEB = Path(__file__).resolve().parent / "web"
JS, LIMIT = "text/javascript; charset=utf-8", 8_000_000
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/house.pack": ("house.pack", "application/octet-stream"),
    **{f"/{name}.js": (f"{name}.js", JS) for name in (
        "app", "house-plan", "house-things", "house-sim", "house",
        "scan-files", "scan-read", "scan-real", "scan-rooms")},
}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; worker-src 'self'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin",
}


def view(place: Place) -> dict[str, Any]:
    layers = {kind: layer for kind, layer in KINDS.items()}
    return {"place": place.as_dict(), "drawing": drawing(place), "report": report(place),
            "layers": layers}


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "FranklinEnvironments", ""
    first: Place
    hosts: frozenset[str]

    def log_message(self, *args: Any) -> None:
        return

    def answer(self, status: int, body: bytes, kind: str, cache: str = "no-store") -> None:
        packed = kind.startswith("text/") or kind == "application/json"
        packed = packed and len(body) > 1000 and "gzip" in self.headers.get("Accept-Encoding", "")
        body = gzip.compress(body, 5, mtime=0) if packed else body
        self.send_response(status)
        for name, value in HEADERS.items():
            self.send_header(name, value)
        if packed:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def give(self, data: Any, status: int = 200) -> None:
        self.answer(status, json.dumps(data).encode(), "application/json")

    def local(self) -> bool:
        """Refuse other sites, including one whose name was pointed at this computer."""
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in self.hosts and (
                origin is None or origin.removeprefix("http://") in self.hosts):
            return True
        self.close_connection = True
        self.give({"error": "Only this computer's own page may ask."}, 403)
        return False

    def do_GET(self) -> None:  # noqa: N802
        if not self.local():
            return
        from .cli import examples

        route = self.path.partition("?")[0]
        if route in FILES:
            name, kind = FILES[route]
            self.answer(200, (WEB / name).read_bytes(), kind,
                        "max-age=86400" if name == "house.pack" else "no-cache")
        elif route == "/api/place":
            self.give(view(self.first))
        elif route == "/api/examples":
            self.give([{"id": key, "name": load(path).name} for key, path in examples().items()])
        elif route.startswith("/api/examples/") and route[14:] in examples():
            self.give(view(load(examples()[route[14:]])))
        elif route == "/api/rules":
            self.give(harness_instructions_payload())
        else:
            self.give({"error": "There is nothing here."}, 404)

    def do_POST(self) -> None:  # noqa: N802
        if not self.local():
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if not 0 < size <= LIMIT or self.headers.get_content_type() != "application/json":
            self.close_connection = True
            self.give({"error": "Send JSON of up to 8 MB."}, 400)
            return
        try:
            asked = json.loads(self.rfile.read(size))
            if not isinstance(asked, dict):
                raise ValueError("Send a JSON object.")
            if self.path == "/api/view":
                self.give(view(parse(asked)))
            elif self.path == "/api/cause":
                self.give(find_cause(parse(asked.get("place")), _names(asked.get("failed")),
                                     _names(asked.get("working"))))
            elif self.path == "/api/rules":
                acknowledge_harness(version=asked.get("version"),
                                    content_sha256=asked.get("content_sha256"))
                self.give({"accepted": True})
            else:
                self.give({"error": "There is nothing here."}, 404)
        except (ValueError, RecursionError) as error:
            self.give({"error": str(error) or "That could not be read."}, 400)


def _names(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(one, str) for one in value):
        raise ValueError("Name parts in a list.")
    return value


def make(place: Place, port: int) -> ThreadingHTTPServer:
    handler = type("PlaceHandler", (Handler,), {"first": place})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    port = server.server_address[1]
    handler.hosts = frozenset({f"127.0.0.1:{port}", f"localhost:{port}"})
    return server


def serve(place: Place, port: int) -> None:
    server = make(place, port)
    print(f"{place.name}: http://127.0.0.1:{server.server_address[1]}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
