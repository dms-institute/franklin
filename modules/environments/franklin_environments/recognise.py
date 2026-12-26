# SPDX-License-Identifier: Apache-2.0
"""Furniture and loose things recognised in ordinary pictures, on this computer.

A detector is any object like `Detector`: it takes a picture and gives kinds, boxes and how sure
it is. `Recogniser` finds out where in the place each one stands and hands it to
`Memory.observe`. What the detector is not sure of is held back until a person has said what it
is. A robot with a detector of its own needs none of this and can send `observe` directly.

The detector that comes with this is D-FINE-S trained on COCO: code and weights are under
Apache-2.0. It is downloaded once, on request. No picture leaves this computer."""

from __future__ import annotations

import hashlib
import math
import os
import threading
import time as clock
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np

from .locate import Lens
from .memory import Memory, _yaw, group
from .sight import Block, Eye, into, walls

# The weights published on COCO alone. Those trained on Objects365 as well are better, but their
# authors say that the terms of that data set may apply to them.
MODEL = {
    "name": "D-FINE-S, trained on COCO", "license": "Apache-2.0",
    "source": "https://github.com/Peterande/D-FINE",
    "url": "https://huggingface.co/onnx-community/dfine_s_coco-ONNX/resolve/"
           "a3cf03147a9b86c78475139115c8ac142577352d/onnx/model.onnx",
    "sha256": "cd8a49a945feda6d28c6304ae8ae85c2759ba1d78a5a83a22c5ce8db82ef7238",
    "file": "dfine-s-coco.onnx"}
# What it can name, in the order of its answers. None: not a thing this keeps a record of. People
# are left out on purpose.
NAMES: tuple[str | None, ...] = (
    None, "bicycle", None, None, None, None, None, None, None, None, None, None, None, "bench",
    None, "cat", "dog", None, None, None, None, None, None, None, "backpack", "umbrella", "bag",
    "tie", "suitcase", "frisbee", "skis", "snowboard", "ball", "kite", "baseball bat",
    "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle", "glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake", "chair", "sofa", "plant", "bed",
    "dining table", "toilet", "television", "laptop", "mouse", "remote", "keyboard", "phone",
    "microwave", "stove", "toaster", "sink", "fridge", "book", "clock", "vase", "scissors",
    "teddy bear", "hair dryer", "toothbrush")
# Usual height and width in metres. They are assumptions, used only to judge how far away a thing
# is, and are never written down as the size of a thing.
USUAL: dict[str, tuple[float, float]] = {
    "bench": (0.85, 1.3), "cat": (0.28, 0.4), "dog": (0.5, 0.7), "backpack": (0.45, 0.32),
    "bag": (0.3, 0.35), "suitcase": (0.6, 0.42), "ball": (0.2, 0.2), "bottle": (0.25, 0.075),
    "glass": (0.17, 0.075), "cup": (0.095, 0.09), "bowl": (0.075, 0.16), "banana": (0.08, 0.18),
    "apple": (0.075, 0.075), "orange": (0.075, 0.075), "chair": (0.88, 0.5), "sofa": (0.85, 1.9),
    "plant": (0.5, 0.35), "bed": (0.7, 1.7), "dining table": (0.75, 1.4), "toilet": (0.75, 0.4),
    "television": (0.6, 1.0), "laptop": (0.23, 0.33), "microwave": (0.28, 0.5),
    "stove": (0.88, 0.6), "toaster": (0.19, 0.28), "sink": (0.2, 0.5), "fridge": (1.75, 0.65),
    "clock": (0.28, 0.28), "vase": (0.26, 0.14), "teddy bear": (0.3, 0.25),
}
# Things that stand on the floor. Anything else may lie on a table, a counter or the floor.
STANDS = {"bench", "chair", "sofa", "bed", "dining table", "toilet", "stove", "fridge", "dog",
          "suitcase", "bicycle"}
SPREAD = 0.3  # The usual sizes are off by about this share.
FAR_M = 7.0
WAITING = 100  # Pictures held for a person to look at.


@dataclass(frozen=True)
class Detection:
    kind: str
    sure: float  # the chance that this is right
    box: tuple[float, float, float, float]  # left, top, right and bottom, in pixels


class Detector(Protocol):
    finds: Sequence[str]  # every kind it can name
    hit_rate: float  # how often it finds a thing that is in plain view
    sure_from: float  # from here on it is believed without asking anybody
    ask_from: float  # below this it is not even worth asking

    def __call__(self, picture: np.ndarray) -> list[Detection]:
        """`picture` is in color, as OpenCV reads it."""
        ...


def folder() -> Path:
    home = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(home) / "franklin-environments"


def fetch(into: Path | None = None) -> Path:
    """Download the weights, unless they are already here, and check that they are the right
    ones."""
    path = (into or folder()) / MODEL["file"]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}.part")
        try:
            with urllib.request.urlopen(MODEL["url"], timeout=60) as get, part.open("wb") as out:  # noqa: S310
                while data := get.read(1 << 20):
                    out.write(data)
            _check(part)
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)
    _check(path)
    return path


def _check(path: Path) -> None:
    if hashlib.sha256(path.read_bytes()).hexdigest() != MODEL["sha256"]:
        raise ValueError(f"{path} is not the file that was expected. Delete it and try again.")


class Dfine:
    """D-FINE through OpenCV, on the processor."""

    finds = tuple(sorted({name for name in NAMES if name}))
    hit_rate, sure_from, ask_from = 0.4, 0.85, 0.35
    SIDE = 640
    # Its scores, and how often it was right at each: measured on 60 pictures of rooms from the
    # part of COCO that it was not trained on. A small sample, so take it as a rough guide.
    SCORES = (0.2, 0.42, 0.55, 0.65, 0.75, 0.85, 0.95)
    RIGHT = (0.03, 0.16, 0.39, 0.55, 0.72, 0.91, 0.99)

    def __init__(self, path: Path | None = None) -> None:
        if path is None and not (folder() / MODEL["file"]).exists():
            raise ValueError("The detector is not on this computer yet. Run: "
                             "franklin-environments recognise --get")
        self.net = cv2.dnn.readNetFromONNX(str(path or fetch()))
        self.lock = threading.Lock()

    def __call__(self, picture: np.ndarray) -> list[Detection]:
        high, wide = picture.shape[:2]
        with self.lock:
            self.net.setInput(cv2.dnn.blobFromImage(
                picture, 1 / 255, (self.SIDE, self.SIDE), swapRB=True))
            scores, boxes = self.net.forward(("logits", "pred_boxes"))
        chance = 1 / (1 + np.exp(-scores[0]))
        chance = np.interp(chance, self.SCORES, self.RIGHT)
        chance[:, [i for i, name in enumerate(NAMES) if name is None]] = 0
        kinds = chance.argmax(1)
        made = []
        for row in np.argsort(-chance.max(1)):
            sure = float(chance[row, kinds[row]])
            if sure < self.ask_from:
                break
            x, y, w, h = boxes[0, row]
            box = (max(0.0, (x - w / 2) * wide), max(0.0, (y - h / 2) * high),
                   min(float(wide), (x + w / 2) * wide), min(float(high), (y + h / 2) * high))
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                continue
            # The same thing under two names, or twice: the surer one stays.
            if any(_overlap(box, one.box) > (0.7 if one.kind == NAMES[kinds[row]] else 0.85)
                   for one in made):
                continue
            made.append(Detection(str(NAMES[kinds[row]]), sure, tuple(map(float, box))))
        return made


def _overlap(a: Sequence[float], b: Sequence[float]) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    both = max(0.0, w) * max(0.0, h)
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


@dataclass
class Placed:
    """A thing that was recognised, and where in the place it stands. The doubt is large along the
    line of sight and small across it."""

    kind: str
    sure: float
    at: np.ndarray
    doubt: np.ndarray  # covariance, 3 by 3
    crop: bytes
    pictures: int = 1

    @property
    def sd_m(self) -> float:
        return float(np.sqrt(np.trace(self.doubt) / 3))


@dataclass
class Picture:
    image: np.ndarray
    lens: Lens
    at: np.ndarray
    turn: np.ndarray  # rows: right, down and forward of the camera in the place


def _ways(points: Sequence[tuple[float, float]], lens: Lens) -> np.ndarray:
    """The directions of pixels, as steps right and down for each step ahead."""
    bent = (np.array(points, float) - np.array(lens.size) / 2) / lens.focal_px
    flat = bent.copy()
    for _ in range(12):
        r2 = (flat ** 2).sum(1, keepdims=True)
        flat = bent / (1 + lens.k1 * r2 + lens.k2 * r2 ** 2)
    return np.column_stack([flat, np.ones(len(flat))])


def _crop(image: np.ndarray, box: Sequence[float]) -> bytes:
    """The thing with some of what is around it, for a person to look at."""
    high, wide = image.shape[:2]
    edge = 0.25 * max(box[2] - box[0], box[3] - box[1]) + 8
    x0, y0 = (int(max(0, v - edge)) for v in box[:2])
    x1, y1 = int(min(wide, box[2] + edge)), int(min(high, box[3] + edge))
    part = image[y0:y1, x0:x1].copy()
    thick = max(1, round(max(part.shape[:2]) / 160))
    cv2.rectangle(part, (int(box[0]) - x0, int(box[1]) - y0), (int(box[2]) - x0, int(box[3]) - y0),
                  (255, 140, 60), thick)
    share = min(1.0, 320 / max(part.shape[:2]))
    part = cv2.resize(part, None, fx=share, fy=share, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", part, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()


class Recogniser:
    """Puts what a detector finds into a memory, and keeps what a person has to decide.

    The questions, with their pieces of picture, are held in working memory only."""

    def __init__(self, memory: Memory, detector: Detector) -> None:
        self.memory, self.detector = memory, detector
        self.lock = threading.Lock()
        self.asked: dict[str, dict[str, Any]] = {}
        self.refused: list[tuple[str, np.ndarray]] = []
        self.number = 0

    # Where a thing stands

    def _eye(self, picture: Picture) -> Eye:
        states = {one["id"]: one["state"] for one in self.memory.door_states()}
        return Eye(picture.at, picture.turn, (3.0, 3.0), 0.0, FAR_M,
                   walls=walls(self.memory.place, states))

    def _tops(self, now: float) -> list[Block]:
        """Known things that others can lie on."""
        return [Block(one["id"], tuple(one["position"]), tuple(one["size"]), _yaw(one["rotation"]))
                for one in self.memory.all(now)
                if one["status"] == "seen" and one["size"]
                and one["size"][0] * one["size"][2] > 0.06]

    def _rests(self, eye: np.ndarray, way: np.ndarray, floor_only: bool, tops: list,
               ground: float) -> list[tuple[float, float]]:
        """How far along a line the surfaces are that a thing could stand on, with their height."""
        if way[1] > -0.03:
            return []
        found = [((ground - eye[1]) / way[1], ground)]
        for top in [] if floor_only else tops:
            high = top.middle[1] + top.size[1] / 2
            far = (high - eye[1]) / way[1]
            off = into(top, (eye + way * far)[None])[0]
            if far > 0 and abs(off[0]) < top.size[0] / 2 + 0.05 \
                    and abs(off[2]) < top.size[2] / 2 + 0.05:
                found.append((far, high))
        return sorted(one for one in found if one[0] > 0)

    def place(self, one: Detection, picture: Picture, tops: list, eye: Eye,
              depth_m: np.ndarray | None = None) -> Placed | None:
        """Where it is: from measured distance, from the surface it stands on, or roughly from
        its usual size. None when nothing says how far away it is."""
        x0, y0, x1, y1 = one.box
        wide, high = picture.lens.size
        middle, low, left, right, top = _ways(
            [((x0 + x1) / 2, (y0 + y1) / 2), ((x0 + x1) / 2, y1), (x0, (y0 + y1) / 2),
             (x1, (y0 + y1) / 2), ((x0 + x1) / 2, y0)], picture.lens)
        cut = x0 < 3 or x1 > wide - 3, y0 < 3 or y1 > high - 3
        # Distances here are along the axis of the camera: "ahead".
        usual = USUAL.get(group(one.kind))
        by_size = [size / span for size, span, gone in zip(
            usual, (low[1] - top[1], right[0] - left[0]), cut, strict=True) if not gone] \
            if usual else []
        rough = math.exp(sum(map(math.log, by_size)) / len(by_size)) if by_size else None
        room = self.memory.place.room_at(*map(float, picture.at))
        ground = self.memory.place.ground(room.level if room else 0)
        ahead, sd = None, 0.0
        if depth_m is not None:
            rows, columns = depth_m.shape
            part = depth_m[int((y0 * 0.65 + y1 * 0.35) / high * rows):
                           int((y0 * 0.35 + y1 * 0.65) / high * rows) + 1,
                           int((x0 * 0.65 + x1 * 0.35) / wide * columns):
                           int((x0 * 0.35 + x1 * 0.65) / wide * columns) + 1]
            read = part[np.isfinite(part)]
            if len(read):
                far = float(np.median(read)) / float(np.linalg.norm(middle))
                thick = (right[0] - left[0]) * far * 0.35  # from its front to its middle
                ahead, sd = far + thick, 0.02 + 0.02 * far + 0.5 * thick
        if ahead is None and y1 <= high - 3:  # Its foot is in the picture.
            way = picture.turn.T @ low
            for far, _ in self._rests(picture.at, way, group(one.kind) in STANDS, tops, ground):
                if rough and not 1 / 2.2 < far / rough < 2.2:
                    continue  # It would be a giant or a toy there, so it stands on something else.
                if not rough and group(one.kind) not in STANDS:
                    continue
                thick = (right[0] - left[0]) * far * 0.3
                ahead, sd = far + thick, 0.04 + 0.04 * far + 0.5 * thick
                break
        if ahead is None and rough:
            ahead, sd = rough, SPREAD * rough
        if ahead is None or ahead > FAR_M:
            return None
        line = picture.turn.T @ middle
        # Nothing is seen through a wall, so it is on this side of it.
        for share in (1, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.65, 0.6):
            if 1 - share > 2 * sd / ahead + 0.051:
                return None
            at = picture.at + line * ahead * share
            if eye.reaches(at[None], [])[0]:
                break
        else:
            return None
        ray = line / np.linalg.norm(line)
        across = 0.02 + 0.02 * ahead
        doubt = across ** 2 * np.eye(3) + (sd ** 2 - across ** 2) * np.outer(ray, ray) \
            if sd > across else sd ** 2 * np.eye(3)
        return Placed(group(one.kind), one.sure, at, doubt, _crop(picture.image, one.box))

    # Pictures

    def look(self, image: np.ndarray, lens: Lens, camera: dict[str, Any],
             now: float | None = None, depth_m: Any = None,
             source: str = "recognised in a picture") -> dict[str, Any]:
        """Take in one picture from a camera whose position is known, as `Finder.see` gives it."""
        from .memory import Camera

        now = clock.time() if now is None else now
        cam = Camera(**camera)
        picture = Picture(image, lens, np.array(cam.position, float), cam.turn())
        depth = None if depth_m is None else np.array(depth_m, float)
        found = self.detector(image)
        eye, tops = self._eye(picture), self._tops(now)
        rows = [(one, self.place(one, picture, tops, eye, depth)) for one in found]
        known = self.memory.all(now)
        send, unsure = [], []
        for one, spot in rows:
            if spot is None:
                continue
            # A thing that is known to stand there needs less to be recognised again.
            again = any(group(k["kind"]) == spot.kind and k["position"] and k["status"] == "seen"
                        and _off(spot, k["position"], k["sd_m"] + cam.sd_m) < 2.5 for k in known)
            (send if one.sure >= self.detector.sure_from or again else unsure).append(spot)
        up = 2 * math.degrees(math.atan(lens.size[1] / 2 / lens.focal_px))
        across = 2 * math.degrees(math.atan(lens.size[0] / 2 / lens.focal_px))
        view = {"fov_deg": [across, up], "far_m": 4.0, "min_deg": 3.0,
                "finds": sorted(set(self.detector.finds)), "hit_rate": self.detector.hit_rate}
        if depth is not None:
            view["depth_m"] = depth_m
        made = self.memory.observe(
            time=now, camera=camera, view=view, source=source,
            seen=[{"kind": one.kind, "sure": one.sure, "sd_m": max(0.01, one.sd_m),
                   "from_camera": [float(v) for v in picture.turn @ (one.at - picture.at)]}
                  for one in send])
        asked = [key for one in unsure if (key := self._ask(one, now, camera, source))]
        return made | {"kinds": [one.kind for one in send], "asked": asked,
                       "no_place": [one.kind for one, spot in rows if spot is None]}

    def survey(self, pictures: Sequence[Picture], now: float | None = None,
               source: str = "recognised in the recording", tell: Any = None) -> dict[str, Any]:
        """Take in many pictures of one moment together, such as those of a recording. Each thing
        is placed from all the pictures that show it."""
        now = clock.time() if now is None else now
        tops, things = self._tops(now), []
        for index, picture in enumerate(pictures):
            eye = self._eye(picture)
            spots = [spot for one in self.detector(picture.image)
                     if (spot := self.place(one, picture, tops, eye))]
            taken: set[int] = set()
            for spot in sorted(spots, key=lambda one: -one.sure):
                near = [(gap, i) for i, one in enumerate(things) if i not in taken
                        and one.kind == spot.kind
                        and (gap := _off(spot, one.at, one.doubt)) < 2.5]
                if near:
                    taken.add(min(near)[1])
                    things[min(near)[1]] = _merged(things[min(near)[1]], spot)
                else:
                    taken.add(len(things))
                    things.append(spot)
            if tell:
                tell(index + 1, len(pictures))
        # Something that one picture shows and many others do not is asked about, however sure.
        sure = [one for one in things if one.sure >= self.detector.sure_from]
        made = self.memory.observe(time=now, source=source, seen=[
            {"kind": one.kind, "sure": min(0.99, one.sure), "sd_m": max(0.01, one.sd_m),
             "position": [float(v) for v in one.at]} for one in sure])
        asked = [key for one in things if one.sure < self.detector.sure_from
                 and (key := self._ask(one, now, None, source))]
        return made | {"kinds": [one.kind for one in sure], "asked": asked}

    # Questions for a person

    def _ask(self, one: Placed, now: float, camera: dict[str, Any] | None, source: str
             ) -> str | None:
        with self.lock:
            if any(kind == one.kind and _off(one, at, 0.15) < 2 for kind, at in self.refused):
                return None
            for key, old in self.asked.items():
                if old["one"].kind == one.kind and _off(one, old["one"].at, old["one"].doubt) < 2:
                    if one.sure > old["one"].sure:
                        old |= {"one": one, "time": now, "camera": camera}
                    return key
            if len(self.asked) >= WAITING:
                least = min(self.asked, key=lambda key: self.asked[key]["one"].sure)
                if self.asked[least]["one"].sure >= one.sure:
                    return None
                del self.asked[least]
            self.number += 1
            key = f"question-{self.number}"
            self.asked[key] = {"one": one, "time": now, "camera": camera, "source": source}
            return key

    def questions(self) -> list[dict[str, Any]]:
        """What a person has to decide, the likeliest first."""
        with self.lock:
            rows = sorted(self.asked.items(), key=lambda row: -row[1]["one"].sure)
        out = []
        for key, row in rows:
            one = row["one"]
            room = self.memory.place.room_at(*map(float, one.at))
            out.append({"id": key, "kind": one.kind, "sure": round(one.sure, 2),
                        "position": [round(float(v), 3) for v in one.at],
                        "sd_m": round(one.sd_m, 3), "room": room.id if room else None,
                        "time": row["time"], "picture": one.crop})
        return out

    def answer(self, key: str, kind: str | None) -> dict[str, Any]:
        """A person says what it is, in any word, or None when it is nothing to remember."""
        with self.lock:
            if key not in self.asked:
                raise ValueError(f"there is no question {key!r}")
            row = self.asked.pop(key)
            one: Placed = row["one"]
            if kind is None:
                self.refused = [*self.refused, (one.kind, one.at)][-500:]
                return {"id": None}
        made = self.memory.observe(
            time=row["time"], source=f"{row['source']}, confirmed", seen=[{
                "kind": kind, "position": [float(v) for v in one.at],
                "sd_m": max(0.01, one.sd_m), "sure": 0.99}])
        return {"id": made["seen"][0]["id"]}


def _off(one: Placed, at: Any, more: Any) -> float:
    """How far apart two spots are, counted in standard errors."""
    more = more if isinstance(more, np.ndarray) else more ** 2 * np.eye(3)
    gap = one.at - np.array(at, float)
    return float(np.sqrt(gap @ np.linalg.solve(one.doubt + more + 0.05 ** 2 * np.eye(3), gap)))


def _merged(one: Placed, two: Placed) -> Placed:
    a, b = np.linalg.inv(one.doubt), np.linalg.inv(two.doubt)
    doubt = np.linalg.inv(a + b)
    best = max(one, two, key=lambda row: row.sure)
    # Pictures of one thing share their mistakes, so a second one adds little.
    sure = 1 - (1 - best.sure) * (1 - 0.3 * min(one.sure, two.sure))
    return Placed(one.kind, min(0.99, sure), doubt @ (a @ one.at + b @ two.at),
                  doubt + 0.02 ** 2 * np.eye(3), best.crop, one.pictures + 1)
