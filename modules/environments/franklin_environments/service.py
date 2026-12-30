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
import math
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
    def __init__(self, folder: Path, place: Place, detector: Any = None) -> None:
        self.folder, self.lock, self.detector = folder, threading.Lock(), detector
        self.scan: Any = None  # gives the recording in progress, when the app has one
        self.turn_to(place)
        self.does = {
            "observe": self.observe, "where": self.where, "near": self.near,
            "changes": self.changes, "tell": self.tell, "forget": self.forget, "all": self.all,
            "summary": self.summary, "doors": self.doors, "floor": self.floor,
            "route": self.route, "locate": self.locate, "step": self.step, "lose": self.lose,
            "recognise": self.recognise, "survey": self.survey, "questions": self.questions,
            "answer": self.answer}

    def turn_to(self, place: Place) -> None:
        with self.lock:
            self.memory = Memory(place, memory_file(self.folder, place))
            self.finder: Any = None
            self.recogniser: Any = None
            self.survey_state: dict[str, Any] = {"working": False, "done": 0, "of": 0}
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
               things: list[dict[str, Any]] | None = None, now: float | None = None,
               up: Any = None) -> dict[str, Any]:
        """`picture` is a JPEG or PNG in base64. One camera is followed at a time. `up` is the way
        up as the camera's accelerometer feels it: right, down and ahead."""
        if picture is None and not things:
            raise ValueError("send a picture, or the things that were found in it")
        if up is not None and (len(up) != 3 or not all(map(math.isfinite, up)) or not any(up)):
            raise ValueError("up has three numbers, not all zero")
        image, lens = _picture(picture, fov_deg, focal_px, k1, k2) if picture is not None else (
            None, None)
        return self._find(image, lens, things, now, up)

    def _find(self, image: Any, lens: Any, things: list[dict[str, Any]] | None,
              now: float | None, up: Any = None) -> dict[str, Any]:
        _needs_opencv()
        from .locate import Finder, Lens

        with self.lock:
            if self.finder is None:
                self.finder = Finder(self.memory.place, lens or Lens((1, 1), 1.0), self.memory)
            elif lens:
                self.finder.lens = lens
            finder = self.finder
        return finder.see(image, things, now, up)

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

    # Recognising things in pictures

    def _recogniser(self) -> Any:
        _needs_opencv()
        from .recognise import Dfine, Recogniser

        with self.lock:
            if self.recogniser is None:
                self.detector = self.detector or Dfine()
                self.recogniser = Recogniser(self.memory, self.detector)
            return self.recogniser

    def recognise(self, picture: str, fov_deg: float | None = None, focal_px: float | None = None,
                  k1: float = 0.0, k2: float = 0.0, camera: dict[str, Any] | None = None,
                  depth_m: Any = None, time: float | None = None) -> dict[str, Any]:
        """Find what is in a picture and remember it. Without `camera`, the camera's own position
        is first worked out as `locate` does."""
        able = self._recogniser()
        image, lens = _picture(picture, fov_deg, focal_px, k1, k2)
        at = None
        if camera is None:
            at = self._find(image, lens, None, time)
            if at["status"] == "lost":
                return {"status": "lost", "why": at["why"], "camera": None}
            camera = at["camera"]
        made = able.look(image, lens, camera, time, depth_m)
        return {"status": "found", "camera": camera} | made

    def survey(self) -> dict[str, Any]:
        """Start to look for things in the pictures of the recording that this place came from."""
        able = self._recogniser()
        import cv2
        import numpy as np

        from .locate import Lens
        from .recognise import Picture

        scan = self.scan() if self.scan else None
        views = scan.views() if scan else []
        if not views:
            raise ValueError("There is no recording to look at. Record the rooms first.")
        made = scan.answer["place"]
        if [r["box"] for r in made["rooms"]] != [
                r["box"] for r in json.loads(json.dumps(self.memory.place.as_dict()))["rooms"]]:
            raise ValueError("The recording is of another place than the one that is open.")
        with self.lock:
            if self.survey_state["working"]:
                return dict(self.survey_state)
            state = self.survey_state = {"working": True, "done": 0, "of": len(views)}

        class Reader:
            """Opens one picture at a time, since many of them would not fit in memory."""

            def __len__(self) -> int:
                return len(views)

            def __iter__(self) -> Any:
                for jpeg, size, lens, at, turn in views:
                    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
                    yield Picture(image, Lens(size, float(lens[0]) * max(size), float(lens[1]),
                                              float(lens[2])), at, turn)

        def told(done: int, of: int) -> None:
            state["done"] = done

        def work() -> None:
            try:
                got = able.survey(Reader(), tell=told)
                state["found"], state["asked"] = len(got["seen"]), len(got["asked"])
            except Exception as error:  # noqa: BLE001 - said to the person who asked
                state["error"] = str(error) or type(error).__name__
            finally:
                state["working"] = False

        threading.Thread(target=work, daemon=True).start()
        return dict(state)

    def questions(self) -> dict[str, Any]:
        """What a person has to decide, with a piece of the picture as JPEG in base64."""
        rows = self.recogniser.questions() if self.recogniser else []
        return {"survey": dict(self.survey_state), "count": len(rows), "questions": [
            row | {"picture": base64.b64encode(row["picture"]).decode()} for row in rows[:20]]}

    def answer(self, id: str, kind: str | None = None) -> dict[str, Any]:  # noqa: A002
        """`kind` is what the thing is, in any word. Without it, there is nothing to remember."""
        if not self.recogniser:
            raise ValueError(f"there is no question {id!r}")
        return self.recogniser.answer(id, kind)


def _needs_opencv() -> None:
    try:
        import cv2  # noqa: F401
    except ImportError:
        raise ValueError("working with pictures needs OpenCV on this computer: "
                         'pip install "opencv-python-headless"') from None


def _picture(picture: str, fov_deg: float | None, focal_px: float | None, k1: float, k2: float
             ) -> tuple[Any, Any]:
    _needs_opencv()
    import cv2
    import numpy as np

    from .locate import Lens

    try:
        data = np.frombuffer(base64.b64decode(picture, validate=True), np.uint8)
    except (binascii.Error, ValueError):
        raise ValueError("picture is not base64") from None
    image = cv2.imdecode(data, cv2.IMREAD_COLOR) if len(data) else None
    if image is None:
        raise ValueError("picture is not a JPEG or PNG")
    size = (image.shape[1], image.shape[0])
    if (fov_deg is None) == (focal_px is None):
        raise ValueError("give fov_deg, the angle across the picture, or focal_px")
    if not (1 < fov_deg < 175 if fov_deg is not None else focal_px > 1):
        raise ValueError("no lens is like that")
    focal = Lens.of(size, fov_deg).focal_px if fov_deg is not None else float(focal_px)
    return image, Lens(size, focal, float(k1), float(k2))
