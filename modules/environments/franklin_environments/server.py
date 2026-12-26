# SPDX-License-Identifier: Apache-2.0
"""The app's server. It listens on this computer only until its owner lets a phone in. It writes a
file only when started with a folder to keep things in: the code for phones and measured places."""

from __future__ import annotations

import gzip
import json
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from physical_agent.harness_gate import acknowledge_harness, harness_instructions_payload

from .drawing import drawings, main_level
from .place import KINDS, Place, load, parse, write_private
from .readings import Readings
from .report import report
from .systems import find_cause
from .walls import lines, move

WEB = Path(__file__).resolve().parent / "web"
JS, LIMIT = "text/javascript; charset=utf-8", 8_000_000
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/house.pack": ("house.pack", "application/octet-stream"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    **{f"/{name}.png": (f"{name}.png", "image/png") for name in (
        "icon-180", "icon-192", "icon-512", "icon-mask")},
    **{f"/{name}.js": (f"{name}.js", JS) for name in (
        "app", "capture", "record", "sw", "house-plan", "house-things", "house-sim", "house",
        "scan-files", "scan-read", "scan-real", "scan-rooms")},
}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; worker-src 'self'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; "
    "manifest-src 'self'; media-src 'self' blob:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin",
}


CODE = "abcdefghjkmnpqrstuvwxyz23456789"  # Letters and digits that are hard to mix up.


PRIVATE = ("A list of someone's belongings is private. Keep the memory of a place on a server "
           "without an open address.")


class Guests:
    """The scans of visitors to an open address. Each belongs to the browser that made it, is held
    in memory only, and is gone two hours after it was last used."""

    MOST, PHOTOS, IDLE_S = 8, 150, 7200

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.scans: dict[str, list[Any]] = {}  # visitor: the scan and when it was last used
        self.reading = threading.Semaphore(2)  # pictures read at the same time

    def sweep(self) -> None:
        with self.lock:
            old = time.monotonic() - self.IDLE_S
            self.scans = {k: one for k, one in self.scans.items() if one[1] > old}

    def scan(self, visitor: str, new: Any) -> Any:
        if not re.fullmatch(r"[A-Za-z0-9_-]{22,64}", visitor):
            raise ValueError("Reload this page first.")
        self.sweep()
        with self.lock:
            if visitor not in self.scans:
                if len(self.scans) >= self.MOST:
                    # Opening the page makes an empty scan, which may give way to another.
                    empty = [k for k, one in self.scans.items() if not one[0].photos]
                    if not empty:
                        raise ValueError("Too many people are recording just now. Try again later.")
                    del self.scans[min(empty, key=lambda k: self.scans[k][1])]
                self.scans[visitor] = [new(self.PHOTOS), 0.0]
            self.scans[visitor][1] = time.monotonic()
            return self.scans[visitor][0]


class Access:
    """Who may ask. This computer's own page always may. Any other device needs the code."""

    def __init__(self, place: Place, keep: Path | None = None) -> None:
        self.keep = keep  # the folder that holds the code, so that phones stay let in
        self.home: set[str] = set()  # this computer's own names, with the port
        self.open: set[str] = set()  # names that anyone may use, without a code
        self.guests = Guests()
        self.memory: Any = None  # the loose things of the place, when started with a folder
        self.readings = Readings(place)  # what the sensors of this computer's own place say
        self.away: dict[str, str] = {}  # other names the app answers to: name and full address
        self.code = self._kept() or self._fresh()
        self.shared: ThreadingHTTPServer | None = None
        self.lock = threading.Lock()

    def _kept(self) -> str | None:
        try:
            code = (self.keep / "code").read_text().strip() if self.keep else ""
        except OSError:
            return None
        return code if re.fullmatch(f"[{CODE}]{{12}}", code) else None

    def _fresh(self) -> str:
        code = "".join(secrets.choice(CODE) for _ in range(12))
        if self.keep:
            write_private(self.keep / "code", code + "\n")
        return code

    def share(self, handler: type[Handler], port: int = 0) -> None:
        """Also listen on the local network."""
        with self.lock:
            if self.shared:
                return
            self.shared = ThreadingHTTPServer(("0.0.0.0", port), handler)  # noqa: S104
            port = self.shared.server_address[1]
            self.away |= {f"{ip}:{port}": f"http://{ip}:{port}" for ip in addresses()}
            threading.Thread(target=self.shared.serve_forever, daemon=True).start()

    def stop(self, renew: bool = True) -> None:
        """Close the local network again. A new code also ends every earlier invitation."""
        with self.lock:
            shared, self.shared = self.shared, None
            self.away = {k: v for k, v in self.away.items() if v.startswith("https:")}
            if renew:
                self.code = self._fresh()
        if shared:
            shared.shutdown()
            shared.server_close()

    def name(self, address: str, anyone: bool = False) -> None:
        """Answer to an https address that is passed on to this computer."""
        parts = urlsplit(address.strip().rstrip("/"))
        if parts.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", parts.netloc) \
                or parts.path or parts.query:
            raise ValueError("Give an address like https://my-computer.example.ts.net")
        if anyone and self.memory:
            raise ValueError(PRIVATE)
        with self.lock:
            self.away[parts.netloc.lower()] = f"https://{parts.netloc.lower()}"
            if anyone:
                self.open.add(parts.netloc.lower())

    def told(self) -> dict[str, Any]:
        with self.lock:
            named = [v for k, v in self.away.items() if k not in self.open]
            links = sorted(named, key=lambda one: not one.startswith("https:"))
            return {"on": bool(self.shared), "code": self.code, "addresses": [
                {"address": one, "secure": one.startswith("https:"),
                 "square": _square(f"{one}/#code={self.code}")} for one in links]}


def _shown() -> Place:
    """What a visitor to an open address sees first. Never the place this app was opened with."""
    from .cli import examples

    return load(examples()["house"])


def latest(keep: Path) -> Place | None:
    """The newest kept place that can still be read."""
    for path in sorted(keep.glob("place-*.json"), reverse=True):
        try:
            return load(path)
        except (ValueError, OSError):
            continue
    return None


def addresses() -> list[str]:
    """This computer's addresses on its networks. Nothing is sent: the system is only asked which
    address it would use."""
    found = []
    for toward in ("192.0.2.1", "192.168.0.1", "10.0.0.1", "172.16.0.1", "100.100.100.100"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as link:
            try:
                link.connect((toward, 9))
                ip = link.getsockname()[0]
            except OSError:
                continue
        if ip not in found and not ip.startswith(("127.", "0.")):
            found.append(ip)
    return found


def _square(text: str) -> str | None:
    """A link as a QR code: an SVG path of dark cells, with its size first."""
    try:
        import cv2
    except ImportError:
        return None
    cells = cv2.QRCodeEncoder.create().encode(text)
    dark = "".join(f"M{x} {y}h1v1h-1z" for y, row in enumerate(cells)
                   for x, cell in enumerate(row) if cell == 0)
    return f"{len(cells)} {dark}"


def _wall(asked: dict[str, Any]) -> dict[str, Any]:
    if set(asked) - {"level"} != {"place", "axis", "c", "at", "to"} or asked["axis"] not in (
            "x", "z"):
        raise ValueError("Send the place, and the wall's axis, c and at, and where it moves to.")
    given = {key: asked.get(key, 0) for key in ("c", "at", "to", "level")}
    if any(isinstance(v, bool) or not isinstance(v, int | float) for v in given.values()):
        raise ValueError("c, at, to and level are numbers.")
    return given | {"axis": asked["axis"]}


def view(place: Place) -> dict[str, Any]:
    layers = {kind: layer for kind, layer in KINDS.items()}
    levels = drawings(place)
    first = main_level(place)
    made = {"place": place.as_dict(), "report": report(place), "layers": layers, "level": first,
            "drawing": next(one["drawing"] for one in levels if one["level"] == first),
            "walls": [{key: line[key] for key in ("level", "axis", "c", "a", "b", "rooms")}
                      for one in levels for line in lines(place, one["level"])]}
    return made | ({"levels": levels} if len(levels) > 1 else {})


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "FranklinEnvironments", ""
    timeout = 60
    first: Place
    access: Access
    scan: Any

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

    def at_home(self) -> bool:
        """True for a page opened on this computer itself, and not passed on from another."""
        return (self.headers.get("Host") in self.access.home
                and self.client_address[0] == "127.0.0.1"
                and not any(self.headers.get(name) for name in (
                    "X-Forwarded-For", "Forwarded", "X-Forwarded-Host")))

    def guest(self) -> bool:
        """True for someone who came through the open address."""
        return not self.at_home() and self.headers.get("Host", "").lower() in self.access.open

    def allowed(self, route: str) -> bool:
        """Refuse other sites, including one whose name was pointed at this computer, and devices
        that do not have the code."""
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
        home, away = self.at_home(), self.access.away.get(host.lower())
        if not home and not away or origin not in (None, f"http://{host}" if home else away):
            self.refuse("Only this app's own page may ask.", 403)
            return False
        if home or not route.startswith("/api/") or self.guest():
            return True
        given = self.headers.get("X-Franklin-Code", "")
        if secrets.compare_digest(given.encode(), self.access.code.encode()):
            return True
        self.refuse("Enter the code that the computer shows.", 401)
        return False

    def refuse(self, words: str, status: int) -> None:
        self.close_connection = True
        self.give({"error": words}, status)

    def scanning(self) -> Any:
        """The scan in progress. Loaded late, so that the viewer works without OpenCV."""
        try:
            from . import scan
        except ImportError:
            raise ValueError("Measuring from photos needs OpenCV on the computer: "
                             'pip install "opencv-python-headless"') from None
        if self.guest():
            return self.access.guests.scan(self.headers.get("X-Franklin-Visitor", ""), scan.Scan)
        with self.access.lock:
            if not self.scan:
                self.scan.append(scan.Scan())
        return self.scan[0]

    def do_GET(self) -> None:  # noqa: N802
        route = self.path.partition("?")[0]
        if not self.allowed(route):
            return
        try:
            self.look(route)
        except ValueError as error:
            self.give({"error": str(error)}, 400)

    def look(self, route: str) -> None:
        from .cli import examples

        if route in FILES:
            name, kind = FILES[route]
            self.answer(200, (WEB / name).read_bytes(), kind,
                        "max-age=86400" if name == "house.pack" else "no-cache")
        elif route == "/api/place":
            guest = self.guest()
            place = _shown() if guest else self.first
            self.give(view(place) | {"keeps": bool(self.access.keep) and not guest,
                                     "remembers": bool(self.access.memory) and not guest,
                                     "guest": guest})
        elif route == "/api/examples":
            self.give([{"id": key, "name": load(path).name} for key, path in examples().items()])
        elif route.startswith("/api/examples/") and route[14:] in examples():
            self.give(view(load(examples()[route[14:]])))
        elif route == "/api/readings":
            if self.guest():
                self.refuse("Only the owner of the computer can do this.", 403)
                return
            self.give({"place": self.first.name, "now": time.time(),
                       "readings": self.access.readings.now()})
        elif route == "/api/rules":
            self.give(harness_instructions_payload())
        elif route == "/api/phone":
            if self.at_home():
                self.give(self.access.told())
            else:
                self.refuse("Open this on the computer itself.", 403)
        elif route == "/api/scan":
            self.give(self.scanning().state())
        elif route == "/api/scan/answer":
            self.give(self.found())
        elif route == "/api/scan/sheets":
            self.scanning()
            self.give(self.sheets())
        elif found := re.fullmatch(r"/api/scan/photo/(\d{1,9})", route):
            photo = self.scanning().photos.get(int(found[1]))
            if photo:
                self.answer(200, photo.jpeg, "image/jpeg")
            else:
                self.give({"error": "This picture was removed."}, 404)
        else:
            self.give({"error": "There is nothing here."}, 404)

    def keep(self, place: Place) -> None:
        """Keep a place in the folder this was started with. An earlier one is never replaced."""
        if not self.access.keep:
            raise ValueError("Save the place file instead: this was started without a folder to "
                             "keep places in.")
        with self.access.lock:
            stamp = int(time.time() * 1000)
            while (path := self.access.keep / f"place-{stamp}.json").exists():
                stamp += 1
            write_private(path, json.dumps(place.as_dict(), indent=1) + "\n")
            type(self).first = place
            if self.access.memory:
                self.access.memory.turn_to(place)
                self.access.readings = self.access.memory.readings
            else:
                self.access.readings = Readings(place)
        self.give({"kept": True})

    def found(self) -> dict[str, Any]:
        answer = self.scanning().answer
        if answer is None:
            raise ValueError("Nothing has been worked out yet.")
        if not answer["place"]:
            return answer
        try:
            return answer | {"view": view(parse(answer["place"]))}
        except ValueError as error:
            return answer | {"place": None, "notes": [*answer["notes"], (
                f"The rooms do not fit together yet: {error}. More pictures through the doorways, "
                "with sheets of both rooms in them, usually settle this.")]}

    def sheets(self) -> list[dict[str, Any]]:
        from .scan import FLOOR, SHEETS, sheet_svg

        asked = parse_qs(urlsplit(self.path).query)
        try:
            first, count = (int(asked.get(key, [default])[0])
                            for key, default in (("first", 1), ("count", 8)))
        except ValueError:
            raise ValueError("Say which sheets as numbers.") from None
        if not (1 <= first <= SHEETS and 1 <= count <= 60):
            raise ValueError(f"Sheets run from 1 to {SHEETS}, up to 60 at a time.")
        return [{"id": n, "floor": n >= FLOOR, "svg": sheet_svg(n)}
                for n in range(first, min(first + count, SHEETS + 1))]

    def do_POST(self) -> None:  # noqa: N802
        route = self.path.partition("?")[0]
        if not self.allowed(route):
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        kind = "image/jpeg" if route == "/api/scan/photo" else "application/json"
        most = 1_000_000 if self.guest() and kind != "image/jpeg" else LIMIT
        if not 0 < size <= most or self.headers.get_content_type() != kind:
            self.refuse("Send {} of up to {} MB.".format(
                "a JPEG picture" if kind == "image/jpeg" else "JSON", most // 1_000_000), 400)
            return
        try:
            body = self.rfile.read(size)
            if route == "/api/scan/photo":
                asked = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
                scan = self.scanning()
                with self.access.guests.reading:
                    made = scan.add(body, asked.get("room", ""), asked.get("lens", "photo"),
                                    asked.get("live") == "1")
                self.give(made)
                return
            asked = json.loads(body, parse_constant=_no_number)
            if not isinstance(asked, dict):
                raise ValueError("Send a JSON object.")
            self.act(route, asked)
        except (ValueError, RecursionError) as error:
            self.give({"error": str(error) or "That could not be read."}, 400)

    def act(self, route: str, asked: dict[str, Any]) -> None:
        if self.guest() and (route in ("/api/place", "/api/rules", "/api/readings")
                             or route.startswith("/api/memory")):
            self.refuse("Only the owner of the computer can do this.", 403)
        elif route.startswith("/api/memory/"):
            what, service = route.removeprefix("/api/memory/"), self.access.memory
            if not service:
                self.give({"error": "This was started without --memory."}, 404)
            elif what not in service.does:
                self.give({"error": f"Ask for one of {', '.join(service.does)}."}, 404)
            else:
                self.give(service.ask(what, asked))
        elif route == "/api/readings":
            rows = asked.get("readings")
            if set(asked) != {"readings"} or not isinstance(rows, list):
                raise ValueError('Send {"readings": [{"id": ..., "value": ...}]}.')
            fresh = self.access.readings.put(rows)
            if self.access.memory:
                self.access.memory.doors_said(fresh)
            self.give({"taken": len(rows), "new": len(fresh)})
        elif route == "/api/view":
            self.give(view(parse(asked)))
        elif route == "/api/wall":
            self.give(view(move(parse(asked.get("place")), **_wall(asked))))
        elif route == "/api/place":
            self.keep(parse(asked))
        elif route == "/api/cause":
            self.give(find_cause(parse(asked.get("place")), _names(asked.get("failed")),
                                 _names(asked.get("working"))))
        elif route == "/api/rules":
            acknowledge_harness(version=asked.get("version"),
                                content_sha256=asked.get("content_sha256"))
            self.give({"accepted": True})
        elif route == "/api/phone":
            if not self.at_home():
                self.refuse("Open this on the computer itself.", 403)
                return
            if asked.get("address"):
                self.access.name(str(asked["address"]))
            elif asked.get("on"):
                self.access.share(type(self))
            else:
                self.access.stop()
            self.give(self.access.told())
        elif route.startswith("/api/scan"):
            scan, act = self.scanning(), route.removeprefix("/api/scan")
            if act == "":
                scan.set(asked)
            elif act == "/remove" and isinstance(asked.get("photo"), int):
                scan.remove(asked["photo"])
            elif act == "/marks":
                scan.mark(asked.get("marks"))
            elif act == "/solve":
                scan.start()
            elif act == "/clear":
                scan.clear()
            else:
                self.give({"error": "There is nothing here."}, 404)
                return
            self.give(scan.state())
        else:
            self.give({"error": "There is nothing here."}, 404)


def _no_number(word: str) -> None:
    raise ValueError(f"{word} is not a number that can be used.")


def _names(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(one, str) for one in value):
        raise ValueError("Name parts in a list.")
    return value


def make(place: Place, port: int, keep: Path | None = None,
         memory: Path | None = None) -> ThreadingHTTPServer:
    access = Access(place, keep)
    if memory:
        from .service import Service

        access.memory = Service(memory, place)
        access.readings = access.memory.readings
    handler = type("PlaceHandler", (Handler,), {"first": place, "access": access, "scan": []})
    if memory:
        access.memory.scan = lambda: handler.scan[0] if handler.scan else None
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    port = server.server_address[1]
    access.home |= {f"127.0.0.1:{port}", f"localhost:{port}"}
    return server


def serve(place: Place, port: int, phone: bool = False, address: str | None = None,
          keep: Path | None = None, anyone: list[str] | None = None,
          memory: Path | None = None) -> None:
    if anyone and memory:
        raise ValueError(PRIVATE)
    server = make(place, port, keep, memory)
    handler = server.RequestHandlerClass
    access: Access = handler.access
    print(f"{place.name}: http://127.0.0.1:{server.server_address[1]}  (Ctrl+C to stop)")
    try:
        if address:
            access.name(address)
        if anyone:
            for one in anyone:
                access.name(one, anyone=True)
                print(f"Open to anyone: {one}")

            def tidy() -> None:
                while True:
                    time.sleep(300)
                    access.guests.sweep()

            threading.Thread(target=tidy, daemon=True).start()
        if phone:
            access.share(handler, port + 1 if port else 0)
        for one in access.told()["addresses"]:
            # With a folder the code stays the same, so it does not belong in a log.
            print(f"On a phone: {one['address']}" + ("" if keep else f"/#code={access.code}"))
        if keep:
            print(f"The code for phones is in {keep / 'code'} and under \"Use a phone\".")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        access.stop(renew=False)
        access.readings.save()
        server.server_close()
