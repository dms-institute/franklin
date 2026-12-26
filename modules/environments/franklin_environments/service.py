# SPDX-License-Identifier: Apache-2.0
"""The memory over local HTTP: `POST /api/memory/<what>` with a JSON object.

The names and arguments are those of `Memory`, `Space` and `Finder`. Only this computer and
devices with the code are answered. A server with an address that is open to anyone has no
memory at all, because a list of someone's belongings is private."""

from __future__ import annotations

import base64
import binascii
import hashlib
import inspect
import json
import threading
import time
from pathlib import Path
from typing import Any

from .memory import Memory
from .place import Place
from .readings import Readings

AHEAD_S = 60  # A camera's clock may be this far ahead of this computer's.


def memory_file(folder: Path, place: Place) -> Path:
    """The file for one place. A place that was measured anew has other coordinates, so it gets
    a memory of its own."""
    rooms = [room.model_dump(mode="json", include={"id", "box", "outline", "level"})
             for room in place.rooms]
    mark = hashlib.sha256(json.dumps([place.name, rooms]).encode()).hexdigest()[:12]
    return folder / f"memory-{mark}.json"


class Service:
    def __init__(self, folder: Path, place: Place) -> None:
        self.folder, self.lock = folder, threading.Lock()
        self.turn_to(place)
        self.does = {
            "observe": self.observe, "where": self.where, "near": self.near,
            "changes": self.changes, "tell": self.tell, "forget": self.forget, "all": self.all,
            "summary": self.summary, "doors": self.doors, "floor": self.floor,
            "route": self.route, "locate": self.locate, "step": self.step, "lose": self.lose}

    def turn_to(self, place: Place) -> None:
        with self.lock:
            self.memory = Memory(place, memory_file(self.folder, place))
            self.finder: Any = None
            path = memory_file(self.folder, place)
            self.readings = Readings(place, path.with_name(f"readings-{path.stem[7:]}.json"))

    def doors_said(self, fresh: list[dict[str, Any]]) -> None:
        """Let the memory know of doors that a sensor saw move, for the next route."""
        for one in fresh:
            sensor = self.readings.sensors[one["id"]]
            if sensor.measures == "door" and sensor.opening:
                self.memory.observe(time=one["time"], source=f"sensor {sensor.id}",
                                    doors=[{"id": sensor.opening, "state": one["value"]}])

    def ask(self, what: str, asked: dict[str, Any]) -> dict[str, Any]:
        """Answer one question. Raises KeyError for a name that is not here."""
        does = self.does[what]
        try:
            inspect.signature(does).bind(**asked)
        except TypeError as error:
            raise ValueError(f"{what}: {error}") from None
        try:
            return does(**asked)
        except (AttributeError, IndexError, KeyError, OverflowError, TypeError) as error:
            raise ValueError(f"{what}: a value has the wrong form ({error})") from None

    def observe(self, **observation: Any) -> dict[str, Any]:
        when = observation.get("time")
        if isinstance(when, int | float) and when > time.time() + AHEAD_S:
            raise ValueError("this observation is from the future; send seconds since 1970")
        return self.memory.observe(observation)

    def where(self, what: str, now: float | None = None) -> dict[str, Any]:
        return self.memory.where(what, now)

    def near(self, spot: Any, within_m: float = 1.0, now: float | None = None) -> dict[str, Any]:
        return self.memory.near(spot, within_m, now)

    def changes(self, since: float) -> dict[str, Any]:
        return self.memory.changes(since)

    def tell(self, kind: str | None = None, id: str | None = None,  # noqa: A002
             name: str | None = None, position: Any = None, size: Any = None,
             turn: float | None = None, on: str | None = None, inside: str | None = None,
             facts: dict[str, Any] | None = None, moves_every_h: float | None = None
             ) -> dict[str, Any]:
        return self.memory.tell(kind, id=id, name=name, position=position, size=size, turn=turn,
                                on=on, inside=inside, facts=facts, moves_every_h=moves_every_h)

    def forget(self, what: str | None = None, everything: bool = False) -> dict[str, Any]:
        if what is None and everything is not True:
            raise ValueError('say what to forget, or send {"everything": true}')
        return {"forgotten": self.memory.forget(what)}

    def all(self, now: float | None = None) -> dict[str, Any]:
        return {"things": self.memory.all(now)}

    def summary(self, room: str | None = None, around: Any = None, within_m: float = 1.5,
                most: int = 1500, now: float | None = None) -> dict[str, Any]:
        return {"text": self.memory.summary(room, around, within_m, most, now)}

    def doors(self, now: float | None = None) -> dict[str, Any]:
        return {"doors": self.memory.door_states(now)}

    def floor(self, width_m: float = 0.0, room: str | None = None, height_m: float = 1.2,
              step_m: float = 0.02, now: float | None = None) -> dict[str, Any]:
        return self.memory.space(height_m, step_m, now).floor(width_m, room)

    def route(self, start: Any, to: Any, width_m: float, within_m: float | None = None,
              climbs: list[str] | None = None, height_m: float = 1.2, step_m: float = 0.02,
              now: float | None = None) -> dict[str, Any]:
        space = self.memory.space(height_m, step_m, now)
        more = {} if climbs is None else {"climbs": tuple(climbs)}
        return space.route(start, to, width_m, within_m, **more)

    def locate(self, picture: str | None = None, fov_deg: float | None = None,
               focal_px: float | None = None, k1: float = 0.0, k2: float = 0.0,
               things: list[dict[str, Any]] | None = None, now: float | None = None
               ) -> dict[str, Any]:
        """`picture` is a JPEG or PNG in base64. One camera is followed at a time."""
        try:
            import cv2
            import numpy as np

            from .locate import Finder, Lens
        except ImportError:
            raise ValueError("finding the camera needs OpenCV on this computer: "
                             'pip install "opencv-python-headless"') from None
        image, lens = None, None
        if picture is not None:
            try:
                data = np.frombuffer(base64.b64decode(picture, validate=True), np.uint8)
            except (binascii.Error, ValueError):
                raise ValueError("picture is not base64") from None
            image = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE) if len(data) else None
            if image is None:
                raise ValueError("picture is not a JPEG or PNG")
            size = (image.shape[1], image.shape[0])
            if (fov_deg is None) == (focal_px is None):
                raise ValueError("give fov_deg, the angle across the picture, or focal_px")
            if not (1 < fov_deg < 175 if fov_deg is not None else focal_px > 1):
                raise ValueError("no lens is like that")
            focal = Lens.of(size, fov_deg).focal_px if fov_deg is not None else float(focal_px)
            lens = Lens(size, focal, float(k1), float(k2))
        elif not things:
            raise ValueError("send a picture, or the things that were found in it")
        with self.lock:
            if self.finder is None:
                self.finder = Finder(self.memory.place, lens or Lens((1, 1), 1.0), self.memory)
            elif lens:
                self.finder.lens = lens
            finder = self.finder
        return finder.see(image, things, now)

    def step(self, move: Any = (0, 0, 0), turn: Any = (0, 0, 0), sd_m: float = 0.02,
             sd_deg: float = 1.0) -> dict[str, Any]:
        if len(move) != 3 or len(turn) != 3:
            raise ValueError("move and turn have three numbers")
        if self.finder:
            self.finder.step(tuple(move), tuple(turn), sd_m, sd_deg)
        return {"following": bool(self.finder and self.finder.pose)}

    def lose(self) -> dict[str, Any]:
        if self.finder:
            self.finder.lose()
        return {"following": False}
