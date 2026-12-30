# SPDX-License-Identifier: Apache-2.0
"""What a robot or a person last knew about the loose things of a place.

`observe` takes in what a camera saw and which area it looked at. `where`, `near`, `changes` and
`summary` answer from it, always with an age and a certainty. A thing that was not seen for a
while, a thing that was looked for and gone, and a thing that was never seen are three answers.

A list of someone's belongings is private. It stays in memory, or in one file on this computer
that only its owner can read. It is never part of a place file."""

from __future__ import annotations

import json
import math
import re
import threading
import time as clock
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import Field, ValidationError, model_validator
from scipy.optimize import linear_sum_assignment

from .place import Id, Metres, Name, Place, Record, problems
from .sight import Block, Eye, into, opening_ids, samples, walls

SCHEMA = "franklin.environments.memory.v1"
Point = tuple[Metres, Metres, Metres]
Number = Annotated[float, Field(ge=-1e4, le=1e4)]
Chance = Annotated[float, Field(gt=0, lt=1)]
Kind = Annotated[str, Field(min_length=1, max_length=60)]

# Hours after which a thing of this kind has as likely as not been moved. These are assumptions
# for a home, not measurements. `tell(..., moves_every_h=...)` replaces one, and every move that
# is seen makes a thing count as moved more often.
MOVES_H: dict[str, float] = {
    "cup": 2, "glass": 2, "bowl": 2, "plate": 2, "bottle": 2, "spoon": 2, "fork": 2,
    "knife": 2, "phone": 2, "keys": 2, "wallet": 2, "glasses": 2, "remote": 2, "book": 48,
    "books": 240, "laptop": 12, "tablet": 12, "bag": 24, "backpack": 24, "shoes": 24,
    "jacket": 24, "towel": 24, "toy": 12, "ball": 12, "cat": 0.1, "dog": 0.1, "person": 0.02,
    "chair": 48, "office chair": 24, "stool": 48, "box": 72, "bin": 240, "plant": 1500,
    "vase": 700, "lamp": 1500, "floor lamp": 1500, "pan": 24, "pot": 24, "kettle": 100,
    "sofa": 9000, "armchair": 3000, "bed": 18000, "dining table": 6000, "desk": 9000,
    "coffee table": 3000, "side table": 2000, "nightstand": 9000, "dresser": 18000,
    "cabinet": 18000, "wardrobe": 18000, "bookcase": 18000, "shelf": 18000, "counter": 90000,
    "fridge": 18000, "stove": 40000, "washer": 40000, "toilet": 90000, "bath": 90000,
    "sink": 90000, "television": 9000, "tv stand": 9000, "picture": 9000, "rug": 3000,
}
OTHERWISE_H = 24.0
SAME = {
    "mug": "cup", "teacup": "cup", "coffee cup": "cup", "couch": "sofa", "tv": "television",
    "key": "keys", "cell phone": "phone", "mobile phone": "phone", "smartphone": "phone",
    "table": "dining table", "trash can": "bin", "refrigerator": "fridge", "oven": "stove",
    "potted plant": "plant", "wine glass": "glass", "handbag": "bag", "notebook": "laptop",
}
# Facts for handling. Each is said by someone or stays missing: none is guessed from the kind.
FACTS: dict[str, type] = {
    "weight_kg": float, "fragile": bool, "sharp": bool, "hot": bool, "holds_liquid": bool,
    "may_move": bool, "may_discard": bool,
}
STALE_S = {"hot": 3600.0, "holds_liquid": 12 * 3600.0}  # After this a fact is missing again.
LAYERS = 1.8  # Metres of height in which loose things are found, for the size of the search.
GONE = 0.15  # Looked for so well that the chance it is still there is below this.
MISSED = 0.06  # And the chance that all those looks overlooked it is below this, at any age.
LATELY = 0.5  # Below this certainty a thing counts as not seen lately.
STAYED = 0.95  # Even just after it was seen, a thing may have been taken away.
EVENTS, MOVES = 2000, 10


class Camera(Record):
    """Where the camera was. `sd_m` and `sd_deg` are its standard errors."""

    position: Point
    forward: tuple[Number, Number, Number]
    up: tuple[Number, Number, Number] = (0, 1, 0)
    sd_m: Annotated[float, Field(ge=0, le=20)]
    sd_deg: Annotated[float, Field(ge=0, le=180)]

    @model_validator(mode="after")
    def check(self) -> Camera:
        if np.linalg.norm(np.cross(self.forward, self.up)) < 1e-3 * (
                np.linalg.norm(self.forward) * np.linalg.norm(self.up) + 1e-9):
            raise ValueError("forward and up must point in different directions")
        return self

    def turn(self) -> np.ndarray:
        """Rows: right, down and forward of the camera in the place."""
        ahead = np.array(self.forward, float)
        ahead /= np.linalg.norm(ahead)
        right = np.cross(ahead, np.array(self.up, float))
        right /= np.linalg.norm(right)
        return np.stack([right, np.cross(ahead, right), ahead])


class View(Record):
    """The area that was in view, and what the detector can find in it. Without this, nothing
    that is missing from `seen` counts as looked for."""

    fov_deg: tuple[Annotated[float, Field(gt=1, lt=175)], Annotated[float, Field(gt=1, lt=175)]]
    near_m: Annotated[float, Field(ge=0, le=10)] = 0.1
    far_m: Annotated[float, Field(gt=0, le=60)] = 4.0
    min_deg: Annotated[float, Field(ge=0, le=60)] = 1.5  # smaller things are not found
    finds: Annotated[tuple[Kind, ...], Field(max_length=2000)] | None = None
    hit_rate: Chance = 0.8  # how often the detector finds a thing that is in plain view
    # Distance to the nearest surface, in rows from the top left. None where nothing was measured.
    depth_m: Annotated[tuple[tuple[Annotated[float, Field(ge=0, le=200)] | None, ...], ...],
                       Field(max_length=256)] | None = None

    @model_validator(mode="after")
    def check(self) -> View:
        if self.depth_m is not None and (
                not self.depth_m or not self.depth_m[0]
                or len({len(row) for row in self.depth_m}) != 1 or len(self.depth_m[0]) > 256):
            raise ValueError("depth_m needs rows of equal length, up to 256 by 256")
        return self


class Seen(Record):
    """One thing in a picture. Give `position` in the place, or `from_camera` in metres to the
    right of, below and ahead of the camera. Both mean the middle of the thing."""

    kind: Kind
    position: Point | None = None
    from_camera: tuple[Number, Number, Number] | None = None
    sd_m: Annotated[float, Field(gt=0, le=5)] = 0.03
    size: tuple[Annotated[float, Field(gt=0, le=20)], ...] | None = None  # width, height, depth
    turn: Annotated[float, Field(ge=-7, le=7)] | None = None  # radians about the vertical
    rotation: tuple[Number, Number, Number, Number] | None = None  # w, x, y, z
    sure: Annotated[float, Field(gt=0, le=1)] = 0.9
    id: Id | None = None  # only when the sender knows which one it is, such as one it carries
    name: Name | None = None
    on: Id | None = None
    inside: Id | None = None
    tone: tuple[Annotated[int, Field(ge=0, le=255)], ...] | None = None
    look: Annotated[tuple[Number, ...], Field(min_length=2, max_length=2048)] | None = None
    facts: dict[str, float | bool] = {}

    @model_validator(mode="after")
    def check(self) -> Seen:
        if (self.position is None) == (self.from_camera is None):
            raise ValueError("give either position or from_camera")
        if any(row is not None and len(row) != 3 for row in (self.size, self.tone)):
            raise ValueError("size and tone have three numbers")
        if self.turn is not None and self.rotation is not None:
            raise ValueError("give turn or rotation, not both")
        if self.rotation and not 0.9 < math.hypot(*self.rotation) < 1.1:
            raise ValueError("rotation is a unit quaternion: w, x, y, z")
        _check_facts(self.facts)
        return self


class Door(Record):
    id: Id
    state: Literal["open", "ajar", "closed"]


class Observation(Record):
    time: Annotated[float, Field(ge=0)]
    camera: Camera | None = None
    view: View | None = None
    seen: Annotated[tuple[Seen, ...], Field(max_length=500)] = ()
    doors: Annotated[tuple[Door, ...], Field(max_length=200)] = ()
    opened: Annotated[tuple[Id, ...], Field(max_length=100)] = ()  # looked inside these
    source: Name = "robot camera"

    @model_validator(mode="after")
    def check(self) -> Observation:
        if self.camera is None and (self.view or any(one.from_camera for one in self.seen)):
            raise ValueError("view and from_camera need the camera's position")
        return self


def _check_facts(facts: dict[str, Any]) -> None:
    for name, value in facts.items():
        if name not in FACTS:
            raise ValueError(f"unknown fact {name!r}; use {', '.join(FACTS)}")
        if (FACTS[name] is bool) != isinstance(value, bool):
            raise ValueError(f"{name} is {'true or false' if FACTS[name] is bool else 'a number'}")
        if name == "weight_kg" and not 0 < value < 5000:
            raise ValueError("weight_kg must be above 0")


def group(kind: str) -> str:
    """One word for kinds that mean the same."""
    kind = re.sub(r"[\s_-]+", " ", kind.strip().lower())
    return SAME.get(kind, kind)


class Memory:
    """The loose things of one place. Safe to use from several threads.

    Times are seconds since 1970. Every question takes `now`, which is the present if left out."""

    def __init__(self, place: Place, path: str | Path | None = None,
                 now: float | None = None) -> None:
        self.place, self.path = place, Path(path) if path else None
        self.lock = threading.RLock()
        self.things: dict[str, dict[str, Any]] = {}
        self.events: list[dict[str, Any]] = []
        self.doors: dict[str, dict[str, Any]] = {}
        self.alias: dict[str, str] = {}  # a second record of one thing, and the one it became
        self.looked: dict[str, list[float]] = {}  # patch of floor: first and last time in view
        self.count: dict[str, int] = {}
        self.saved = 0.0
        self.openings = opening_ids(place)
        self.fixed = ({one.id: one.name for room in place.rooms for one in room.storage}
                      | {part.id: part.name for part in place.parts})
        self.patches = self._patches()
        if self.path and self.path.exists():
            self._load()
        else:
            self._adopt(clock.time() if now is None else now)

    # Taking in

    def observe(self, observation: Observation | dict[str, Any] | None = None,
                **given: Any) -> dict[str, Any]:
        """Take in what a camera saw. Returns what each seen thing was taken for, in the order
        given, and which known things were looked for and are gone."""
        if not isinstance(observation, Observation):
            observation = _read(Observation, {"time": clock.time(), **(observation or {}), **given})
        with self.lock:
            return self._observe(observation)

    def _observe(self, now: Observation) -> dict[str, Any]:
        for door in now.doors:
            if door.id not in self.openings:
                raise ValueError(f"there is no door {door.id!r}; there are "
                                 f"{', '.join(self.openings) or 'none in this place'}")
        for one in now.seen:
            for name in (one.on, one.inside):
                self._known(name)
            if one.id and self.alias.get(one.id, one.id) not in self.things:
                raise ValueError(f"there is no thing {one.id!r}; leave id out for a new one")
        started = len(self.events)
        for door in now.doors:
            last = self.doors.get(door.id, {})
            if last.get("time", now.time) > now.time:
                continue  # Something newer is known, from another camera or a sensor.
            old = last.get("state")
            self.doors[door.id] = {"state": door.state, "time": now.time, "source": now.source}
            if old != door.state:
                self._event(now.time, door.id, "door", state=door.state)
        eye = self._eye(now)
        spots = [self._spot(one, now, eye) for one in now.seen]
        share = self._in_view(now, eye, spots)
        taken, doubts = self._match(now, spots, share)
        answers = []
        for index, (one, (at, sd)) in enumerate(zip(now.seen, spots, strict=True)):
            if index in taken:
                key, chance = taken[index]
                how = self._again(key, one, at, sd, now, eye)
                answers.append({"id": key, "how": how, "same": round(chance, 2)})
            else:
                key = self._new(one, at, sd, now, eye, doubts.get(index, []))
                answers.append({"id": key, "how": "new", "same": 0.0})
                if doubts.get(index):
                    answers[-1]["may_be"] = doubts[index]
        found = {one["id"] for one in answers}
        for key in found:
            self._misnamed(key, now.time)
        self._missed(now, eye, share, found)
        self._settle(now.time)
        for one in answers:
            one["id"] = self.alias.get(one["id"], one["id"])
        self._look(now.time, eye)
        fresh = self.events[started:]
        self.save(soon=not fresh)
        return {"time": now.time, "seen": answers, "events": fresh,
                "gone": [one["id"] for one in fresh if one["what"] == "gone"]}

    def _eye(self, now: Observation) -> Eye | None:
        if not now.camera:
            return None
        view = now.view
        fov = tuple(math.radians(v) for v in view.fov_deg) if view else (0.0, 0.0)
        depth = np.array(view.depth_m, float) if view and view.depth_m else None
        return Eye(np.array(now.camera.position, float), now.camera.turn(), fov,
                   view.near_m if view else 0, view.far_m if view else 0, now.camera.sd_m,
                   math.radians(now.camera.sd_deg), depth,
                   walls(self.place, {k: v["state"] for k, v in self.doors.items()}))

    @staticmethod
    def _spot(one: Seen, now: Observation, eye: Eye | None) -> tuple[np.ndarray, float]:
        """Where a seen thing is in the place, and the standard error of that."""
        if one.position:
            return np.array(one.position, float), one.sd_m
        off = np.array(one.from_camera, float)
        far = float(np.linalg.norm(off))
        return eye.at + eye.turn.T @ off, math.hypot(one.sd_m, eye.sd_m, eye.sd_rad * far)

    def _block(self, thing: dict[str, Any]) -> Block:
        return Block(thing["id"], tuple(thing["position"]), tuple(thing["size"] or (0.1,) * 3),
                     _yaw(thing["rotation"]))

    def _in_view(self, now: Observation, eye: Eye | None, spots: list) -> dict[str, float]:
        """For each known thing in plain view: the chance that this look would have found it."""
        if eye is None or now.view is None:
            return {}
        solid = [self._block(t) for t in self.things.values()
                 if t["size"] and not t["gone"] and min(t["size"]) > 0.02
                 and self._certainty(t, now.time) > 0.3]
        solid += [Block("", tuple(at), one.size, one.turn or _yaw(one.rotation) or 0.0)
                  for one, (at, _) in zip(now.seen, spots, strict=True)
                  if one.size and min(one.size) > 0.02]
        finds = {group(kind) for kind in now.view.finds} if now.view.finds is not None else None
        out = {}
        for key, thing in self.things.items():
            if not thing["position"] or thing["on"] == "robot":
                continue
            if finds is not None and group(thing["kind"]) not in finds:
                continue
            if finds is None and now.source not in thing["sources"]:
                continue  # Nobody said that this detector can find such a thing.
            holder = thing["inside"]
            if holder and holder not in now.opened and not (
                    holder in self.things and self.things[holder]["open"]):
                continue
            mine = self._block(thing)
            points = samples(mine)
            shown = eye.inside(points)
            if shown.mean() < 0.6:
                continue
            middle = np.array(mine.middle)
            others = []
            for block in solid:
                if block.id == key or np.linalg.norm(np.array(block.middle) - middle) < 0.03:
                    continue
                if (np.abs(into(block, middle[None])[0]) < np.array(block.size) / 2).all():
                    # It lies within the outline of something, such as an open shelf. Then only a
                    # look from where it was seen before says anything.
                    if not self._from_there(thing, eye, 35):
                        break
                    continue
                others.append(block)
            else:
                shown &= eye.reaches(points, others)
                far = float(np.linalg.norm(middle - eye.at))
                wide = math.degrees(2 * math.atan2(float(np.median(mine.size)) / 2, far))
                if shown.mean() >= 0.6 and wide >= now.view.min_deg:
                    out[key] = now.view.hit_rate * float(shown.mean())
        return out

    @staticmethod
    def _from_there(thing: dict[str, Any], eye: Eye, degrees: float) -> bool:
        if not thing["eye"]:
            return False
        middle = np.array(thing["position"])
        one, two = eye.at - middle, np.array(thing["eye"]) - middle
        size = np.linalg.norm(one) * np.linalg.norm(two)
        return size > 0 and float(one @ two) / size > math.cos(math.radians(degrees))

    def _match(self, now: Observation, spots: list, share: dict[str, float]
               ) -> tuple[dict[int, tuple[str, float]], dict[int, list[str]]]:
        """Which seen thing is which known thing. Each pair is weighed against the case that the
        seen thing is one nobody knew of."""
        taken: dict[int, tuple[str, float]] = {}
        for index, one in enumerate(now.seen):
            if one.id:
                key = self.alias.get(one.id, one.id)
                if any(key == other for other, _ in taken.values()):
                    raise ValueError(f"{one.id!r} is in this observation twice")
                taken[index] = (key, 1.0)
        fixed = {key for key, _ in taken.values()}
        rows = [i for i in range(len(now.seen)) if i not in taken]
        keys = [k for k in self.things if k not in fixed]
        if not rows or not keys:
            return taken, {}
        odds = np.array([[self._odds(self.things[key], now.seen[i], *spots[i], now.time,
                                     share.get(key, 0.0)) for key in keys] for i in rows])
        # One more column for each seen thing: that it is new, with odds of one.
        full = np.concatenate([odds, np.where(np.eye(len(rows)), 0.0, -1e6)], axis=1)
        for row, column in zip(*linear_sum_assignment(full, maximize=True), strict=True):
            if column < len(keys) and odds[row, column] > 0:
                taken[rows[row]] = (keys[column], _chance(odds[row, column]))
        used = {key for key, _ in taken.values()}
        doubts = {}
        for row, index in enumerate(rows):
            if index not in taken:
                order = np.argsort(-odds[row])
                doubts[index] = [keys[c] for c in order if odds[row, c] > math.log(0.02)
                                 and keys[c] not in used][:3]
        return taken, doubts

    def _odds(self, thing: dict[str, Any], one: Seen, at: np.ndarray, sd: float, now: float,
              share: float) -> float:
        """Logarithm of how much better "this is that thing" explains a sighting than "this is a
        thing nobody knew of"."""
        alike = _alike(thing, one)
        if alike < -50:
            return -1e6
        room = max(4.0, sum(_area(r.corners()) for r in self.place.rooms)) * LAYERS
        new = self._unknown(at, now) / room
        if not thing["position"]:
            return alike + math.log(0.5 / room / new)  # Told of, but never seen.
        spread = math.hypot(sd, thing["sd_m"], 0.01)
        off = float(np.linalg.norm(at - np.array(thing["position"])))
        stays = self._there(thing, now)
        here = stays * _bell(off, spread)
        moved = (1 - stays) * (0.5 * _bell(off, 0.4) + 0.5 / room)
        without = new * (stays * (1 - share) + (1 - stays))
        return alike + math.log((here + moved) / without + 1e-300)

    def _unknown(self, at: np.ndarray, now: float) -> float:
        """How many unknown things of one kind to expect: few where someone looked before."""
        first = self.looked.get(self._patch(at), [now])[0]
        return 0.3 if first < now - 300 else 3.0

    def _again(self, key: str, one: Seen, at: np.ndarray, sd: float, now: Observation,
               eye: Eye | None) -> str:
        thing = self.things[key]
        if now.time < (thing["last_seen"] or 0):
            return "older than what is known"
        was, how, sd_was = thing["position"], "same", thing["sd_m"]
        if was:
            off = float(np.linalg.norm(at - np.array(was)))
            # Rests on something else, or is farther off than the errors explain.
            if off > max(0.12, 3 * math.hypot(sd, thing["sd_m"])):
                how = "moved"
        else:
            how = "found"
        if how == "same":
            # Errors of the camera's position are shared by many pictures, so an average of them
            # is never taken to be better than a centimetre.
            gain = max(0.15, thing["sd_m"] ** 2 / (thing["sd_m"] ** 2 + sd ** 2))
            at = np.array(was) + gain * (at - np.array(was))
            thing["sd_m"] = max(0.01, math.sqrt((1 - gain) ** 2 * thing["sd_m"] ** 2
                                                + gain ** 2 * sd ** 2))
        else:
            thing["sd_m"] = max(0.005, sd)
        rested = (thing["on"], thing["inside"])
        if how != "same":
            thing["called"] = {}
            thing["before"] = {name: thing[name] for name in (
                "size", "tone", "look", "rotation", "real", "eye", "gone", "missed", "looks",
                "swapped")} | {
                    "sd_m": sd_was}
        word = group(one.kind)
        thing["called"][word] = thing["called"].get(word, 0) + 1
        thing["position"] = [round(float(v), 4) for v in at]
        if one.rotation or one.turn is not None:
            thing["rotation"] = _quaternion(one)
        if one.size:
            old = thing["size"]
            thing["size"] = [round(v, 4) for v in one.size] if not old or how == "moved" else [
                round(a + 0.3 * (b - a), 4) for a, b in zip(old, one.size, strict=True)]
        self._describe(thing, one, now)
        thing["on"], thing["inside"] = self._rests(thing, one)
        if how == "moved":
            thing["moves"] = [*thing["moves"], {
                "time": now.time, "from": was, "to": thing["position"], "off": rested[0],
                "out_of": rested[1], "last_seen_there": thing["last_seen"]}][-MOVES:]
            thing["moved"] += 1
            self._carry(key, np.array(thing["position"]) - np.array(was))
            self._mix(key)
        elif thing["gone"]:
            how = "back"
        if how != "same":
            self._event(now.time, key, how, **({"from": was} if was else {}),
                        to=thing["position"], room=self._room(thing))
        # That it was real where it stood says nothing about the new spot, which one look may have
        # got wrong.
        doubt = 1 - thing["real"] if how == "same" else 1.0
        if not (thing["eye"] and eye and self._from_there(thing, eye, 15)):
            doubt *= 1 - 0.95 * one.sure
        thing |= {"last_seen": now.time, "source": now.source, "gone": None, "missed": 1.0,
                  "looks": [], "real": min(0.99, max(1 - doubt, 0.95 * one.sure)),
                  "eye": [round(float(v), 3) for v in eye.at] if eye else None, "may_be": []}
        if now.source not in thing["sources"]:
            thing["sources"].append(now.source)
        self._separate(key)
        return how

    def _misnamed(self, key: str, now: float) -> None:
        """A detector gave a thing a wrong word once, so it was taken for another thing that had
        moved. Later looks tell. Then the two are taken apart, and
        the other is known as it was before."""
        thing = self.things[key]
        called, own = thing["called"], group(thing["kind"])
        if thing["piece"] is not None or thing["name"]:
            return  # A person or a scan said what it is.
        word = max(called, key=called.get, default=own)
        if word == own or called[word] < 3 or called[word] < 3 * called.get(own, 0):
            return
        if not thing["before"] or not thing["moves"]:
            thing["kind"] = word  # It was wrongly named from the start.
            return
        new = self._blank(word)
        last = thing["moves"][-1]
        self.things[new["id"]] = new
        new |= {name: thing[name] for name in (
            "position", "rotation", "size", "sd_m", "on", "inside", "tone", "look", "last_seen",
            "source", "sources", "real", "eye", "called")} | {"first_seen": last["time"]}
        thing |= thing["before"] | {
            "position": last["from"], "on": last["off"], "inside": last["out_of"],
            "last_seen": last["last_seen_there"], "moves": thing["moves"][:-1],
            "moved": thing["moved"] - 1, "called": {}, "before": None}
        for other in self.things.values():
            if key in other["swapped"] and other["id"] not in thing["swapped"]:
                other["swapped"] = [k for k in other["swapped"] if k != key]  # It never moved.
        self._event(now, new["id"], "new", to=new["position"], room=self._room(new),
                    was_taken_for=key)
        self._event(now, key, "corrected", to=thing["position"], room=self._room(thing),
                    was_really=new["id"])
        for other in self.things.values():
            if other is not thing and group(other["kind"]) == own and not other["name"] and (
                    other["first_seen"] or 0) > (thing["last_seen"] or 0):
                other["may_be"] = sorted({*other["may_be"], key})

    def _new(self, one: Seen, at: np.ndarray, sd: float, now: Observation, eye: Eye | None,
             doubts: list[str]) -> str:
        thing = self._blank(group(one.kind) if group(one.kind) in MOVES_H else one.kind)
        key = thing["id"]
        thing |= {"position": [round(float(v), 4) for v in at], "sd_m": max(0.005, sd),
                  "rotation": _quaternion(one), "first_seen": now.time, "last_seen": now.time,
                  "size": [round(v, 4) for v in one.size] if one.size else None,
                  "source": now.source, "sources": [now.source], "real": 0.95 * one.sure,
                  "eye": [round(float(v), 3) for v in eye.at] if eye else None,
                  "may_be": doubts, "known_spot": self._unknown(at, now.time) < 1,
                  "called": {group(one.kind): 1}}
        self.things[key] = thing
        self._describe(thing, one, now)
        thing["on"], thing["inside"] = self._rests(thing, one)
        self._event(now.time, key, "new", to=thing["position"], room=self._room(thing))
        return key

    def _blank(self, kind: str) -> dict[str, Any]:
        kind = kind.strip().lower()
        stem = re.sub(r"[^a-z0-9]+", "-", kind).strip("-") or "thing"
        while True:
            self.count[stem] = self.count.get(stem, 0) + 1
            key = f"{stem[:48]}-{self.count[stem]}"
            if key not in self.things and key not in self.fixed and key not in self.alias:
                break
        return {"id": key, "name": None, "kind": kind, "position": None, "rotation": None,
                "size": None, "sd_m": 0.05, "on": None, "inside": None, "open": False,
                "tone": None, "look": None, "first_seen": None, "last_seen": None,
                "source": None, "sources": [], "real": 0.99, "eye": None, "gone": None,
                "missed": 1.0, "looks": [], "moves": [], "moved": 0, "called": {},
                "before": None, "facts": {},
                "may_be": [], "swapped": [], "known_spot": False, "moves_every_h": None,
                "piece": None}

    def _describe(self, thing: dict[str, Any], one: Seen, now: Observation) -> None:
        if one.name:
            thing["name"] = one.name
        if one.tone:
            thing["tone"] = list(one.tone) if not thing["tone"] else [
                round(a + 0.3 * (b - a)) for a, b in zip(thing["tone"], one.tone, strict=True)]
        if one.look:
            thing["look"] = [round(v, 5) for v in one.look]
        for name, value in one.facts.items():
            old = thing["facts"].get(name)
            # What a person said is not overruled by a robot, except for what changes by itself.
            if not old or old["source"] != "person" or name in STALE_S:
                thing["facts"][name] = {"value": value, "source": now.source, "time": now.time}

    def _rests(self, thing: dict[str, Any], one: Seen) -> tuple[str | None, str | None]:
        """What a thing is on or in: what the sender said, or the highest known top below it."""
        if one.on or one.inside:
            return (self.alias.get(one.on, one.on) if one.on else None,
                    self.alias.get(one.inside, one.inside) if one.inside else None)
        middle = np.array(thing["position"])
        base = middle[1] - (thing["size"][1] / 2 if thing["size"] else 0.05)
        best = (0.0, None)
        for other in self.things.values():
            if other is thing or not other["size"] or not other["position"] or other["gone"] \
                    or other["on"] == thing["id"]:
                continue
            block = self._block(other)
            local = np.abs(into(block, middle[None])[0])
            top = other["position"][1] + other["size"][1] / 2
            within = (local[[0, 2]] < np.array(block.size)[[0, 2]] / 2 + 0.02).all()
            bulk = other["size"][0] * other["size"][2]
            own = thing["size"][0] * thing["size"][2] if thing["size"] else 0.01
            if within and bulk > own and other["position"][1] - other["size"][1] / 2 < base and (
                    base > top - 0.08 and base < top + 0.1) and top > best[0]:
                best = (top, other["id"])
        return best[1], None

    def _carry(self, key: str, way: np.ndarray) -> None:
        """What is inside a thing goes where it goes."""
        for other in self.things.values():
            if other["inside"] == key and other["position"]:
                other["position"] = [round(float(v), 4) for v in np.array(other["position"]) + way]

    def _missed(self, now: Observation, eye: Eye | None, share: dict[str, float],
                found: set[str]) -> None:
        """Count a look at a known spot where the thing was not found."""
        for key, chance in share.items():
            thing = self.things.get(key)
            if thing is None or key in found or now.time <= (thing["last_seen"] or 0):
                continue
            # Two pictures from one spot fail for the same reason, so only the first counts. Where
            # the thing was found from that same spot, a few more count, a second apart.
            # From afar a small step shows the same view again, so the spots must lie farther apart.
            apart = max(0.25, 0.15 * float(np.linalg.norm(eye.at - np.array(thing["position"]))))
            near = [look for look in thing["looks"]
                    if np.linalg.norm(eye.at - np.array(look[1])) < apart]
            proven = thing["eye"] is not None and np.linalg.norm(
                eye.at - np.array(thing["eye"])) < 0.25
            if near and not (proven and len(near) < 4 and now.time - near[-1][0] >= 1):
                continue
            thing["looks"] = [*thing["looks"], [now.time, [round(float(v), 3) for v in eye.at]]][
                -12:]
            thing["missed"] *= 1 - chance
            # Age lowers the odds, but the looks themselves must be strong evidence of absence.
            if not thing["gone"] and len(thing["looks"]) >= 2 and thing["missed"] < MISSED and (
                    self._there(thing, now.time) < GONE):
                thing["gone"] = now.time
                self._event(now.time, key, "gone", **{"from": thing["position"]},
                            room=self._room(thing))

    def _settle(self, now: float) -> None:
        """When a thing is gone, see whether one that turned up elsewhere is the same."""
        lost = [t for t in self.things.values() if t["gone"] and t["position"]]
        new = [t for t in self.things.values() if t["may_be"] and not t["gone"]]
        for thing in sorted(lost, key=lambda t: -t["last_seen"]):
            best = (0.0, None)
            for other in new:
                if other["id"] not in self.things or other["first_seen"] <= thing["last_seen"]:
                    continue
                alike = _alike(thing, other)
                rate = 0.3 if other["known_spot"] else 3.0
                room = max(4.0, sum(_area(r.corners()) for r in self.place.rooms)) * LAYERS
                off = math.dist(thing["position"], other["position"])
                odds = alike + math.log((1 - self._there(thing, now)) * (
                    0.5 * _bell(off, 0.4) + 0.5 / room) * room / rate)
                if odds > best[0]:
                    best = (odds, other)
            if best[1]:
                self._merge(thing, best[1], now, _chance(best[0]))

    def _merge(self, thing: dict[str, Any], other: dict[str, Any], now: float, chance: float
               ) -> None:
        key, was = thing["id"], thing["position"]
        del self.things[other["id"]]
        self.alias = {k: key if v == other["id"] else v for k, v in self.alias.items()}
        self.alias[other["id"]] = key
        for one in self.things.values():
            one["may_be"] = [k for k in one["may_be"] if k != other["id"]]
            if other["id"] in one["swapped"]:
                one["swapped"] = sorted({key, *one["swapped"]} - {other["id"], one["id"]})
            for link in ("on", "inside"):
                if one[link] == other["id"]:
                    one[link] = key
        thing["moves"] = [*thing["moves"], {
            "time": other["first_seen"], "from": was, "to": other["position"], "off": thing["on"],
            "out_of": thing["inside"], "last_seen_there": thing["last_seen"]}, *other["moves"]][
                -MOVES:]
        thing["moved"] += 1 + other["moved"]
        keep = {name: other[name] for name in (
            "position", "rotation", "size", "sd_m", "on", "inside", "tone", "look", "last_seen",
            "source", "real", "eye", "missed", "looks", "called") if other[name] is not None
            or name in ("on", "inside")}
        thing |= keep | {"gone": None, "may_be": [], "name": thing["name"] or other["name"],
                         "facts": other["facts"] | thing["facts"],
                         "sources": sorted({*thing["sources"], *other["sources"]}),
                         "swapped": sorted({*thing["swapped"], *other["swapped"]})}
        self._event(now, key, "moved", **{"from": was}, to=thing["position"],
                    room=self._room(thing), was_called=other["id"], same=round(chance, 2))
        self._separate(key)
        self._mix(key)

    def _separate(self, key: str) -> None:
        """A thing was just seen, so nothing else can be the same one."""
        for other in self.things.values():
            if key in other["may_be"]:
                other["may_be"] = [k for k in other["may_be"] if k != key]

    def _mix(self, key: str) -> None:
        """A thing moved. No picture can tell it from another one that looks just the same, so
        either may now stand where the other is thought to be, until a person says which is
        which."""
        thing = self.things[key]
        for other in self.things.values():
            # A given name says who a thing was, not what it looks like. Two things of which no
            # look is known cannot be told apart either.
            if other is not thing and other["position"] and group(other["kind"]) == group(
                    thing["kind"]) and _alike(thing | {"name": None}, other) >= 0:
                thing["swapped"] = sorted({*thing["swapped"], other["id"]})
                other["swapped"] = sorted({*other["swapped"], key})

    def _told_apart(self, key: str) -> None:
        """A person said that this is the one, so it was not swapped with another."""
        self.things[key]["swapped"] = []
        for other in self.things.values():
            other["swapped"] = [k for k in other["swapped"] if k != key]

    # Being told

    def tell(self, kind: str | None = None, *, id: str | None = None,  # noqa: A002
             name: str | None = None, position: Point | None = None, size: Any = None,
             turn: float | None = None, on: str | None = None, inside: str | None = None,
             facts: dict[str, Any] | None = None, moves_every_h: float | None = None,
             source: str = "person", now: float | None = None) -> dict[str, Any]:
        """Say something about a thing: a new one, or a known one by its id. Without a position
        it is known of, and `where` says that it was never seen."""
        now = clock.time() if now is None else now
        facts = facts or {}
        with self.lock:
            _check_facts(facts)
            self._known(on), self._known(inside)
            if on and inside:
                raise ValueError("a thing is on something or inside it, not both")
            if moves_every_h is not None and not 0 < moves_every_h < 1e6:
                raise ValueError("moves_every_h is a number of hours above 0")
            if id is None and not kind:
                raise ValueError("say which kind of thing it is, or give the id of a known one")
            if id is not None and self.alias.get(id, id) not in self.things:
                raise ValueError(f"there is no thing {id!r}")
            holder = self.things.get(on or inside or "")
            if position is None and holder and holder["position"]:
                high = holder["size"][1] / 2 if holder["size"] and on else 0
                position = tuple(np.array(holder["position"]) + (0, high, 0))
            word = kind or self.things[self.alias.get(id, id)]["kind"]
            check = _read(Seen, {"kind": word, "position": position or (0, 0, 0), "size": size,
                                 "turn": turn, "name": name})
            new = id is None
            thing = self._blank(kind) if new else self.things[self.alias.get(id, id)]
            if new:
                self.things[thing["id"]] = thing
            elif kind:
                thing["kind"] = kind.strip().lower()
            if name:
                thing["name"] = name
            if size:
                thing["size"] = [float(v) for v in check.size]
            if turn is not None:
                thing["rotation"] = _quaternion(check)
            if moves_every_h:
                thing["moves_every_h"] = moves_every_h
            if position is not None:
                was = thing["position"]
                far = was and math.dist(was, position) > 0.12
                if far:
                    thing["moves"] = [*thing["moves"], {
                        "time": now, "from": was, "to": list(position), "off": thing["on"],
                        "out_of": thing["inside"], "last_seen_there": thing["last_seen"]}][-MOVES:]
                    thing["moved"] += 1
                thing |= {"position": [round(float(v), 4) for v in position], "sd_m": 0.2,
                          "last_seen": now, "first_seen": thing["first_seen"] or now,
                          "source": source, "gone": None, "missed": 1.0, "looks": [],
                          "eye": None, "may_be": [], "real": 0.99}
                if on or inside:
                    thing["on"], thing["inside"] = on, inside
                else:
                    thing["on"], thing["inside"] = self._rests(thing, check)
                self._separate(thing["id"])
            if (name or position is not None) and source == "person":
                self._told_apart(thing["id"])
            for fact, value in facts.items():
                thing["facts"][fact] = {"value": value, "source": source, "time": now}
            self._event(now, thing["id"], "told", source=source,
                        **({"to": thing["position"]} if position is not None else {}))
            self.save()
            return self._answer(thing, now)

    def forget(self, what: str | None = None) -> int:
        """Forget one thing by its id, or everything. Returns how many things were forgotten."""
        with self.lock:
            if what is None:
                count = len(self.things)
                self.things, self.events, self.doors, self.alias, self.looked = {}, [], {}, {}, {}
                self.count = {}
            else:
                key = self.alias.get(what, what)
                count = int(self.things.pop(key, None) is not None)
                self.events = [e for e in self.events
                               if e["id"] != key and e.get("was_called") != what]
                self.alias = {k: v for k, v in self.alias.items() if v != key}
                for other in self.things.values():
                    other["may_be"] = [k for k in other["may_be"] if k != key]
                    other["swapped"] = [k for k in other["swapped"] if k != key]
                    for link in ("on", "inside"):
                        if other[link] == key:
                            other[link] = None
                    for move in other["moves"]:
                        for link in ("off", "out_of"):
                            if move[link] == key:
                                move[link] = None
            self.save()
            return count

    # Answering

    def where(self, what: str, now: float | None = None) -> dict[str, Any]:
        """Where something is, by id, name or kind, the most certain first. `status` is "seen",
        "not seen lately", "gone" (looked for, and not there) or "never seen"."""
        now = clock.time() if now is None else now
        with self.lock:
            answers = [self._answer(t, now) for t in self._find(what)]
            order = ["seen", "not seen lately", "gone", "never seen"]
            answers.sort(key=lambda a: (order.index(a["status"]), -a["certainty"]))
            return {"asked": what, "status": answers[0]["status"] if answers else "never seen",
                    "answers": answers, "floor_looked_at": self._looked_at()}

    def near(self, spot: Point | str, within_m: float = 1.0, now: float | None = None
             ) -> dict[str, Any]:
        """What is around a position or a thing, the nearest first. Things that are gone from
        there come in a list of their own."""
        now = clock.time() if now is None else now
        with self.lock:
            middle, own = self._middle(spot)
            here, gone = [], []
            for thing in self.things.values():
                if not thing["position"] or thing["id"] == own:
                    continue
                off = math.dist(thing["position"], middle)
                if off <= within_m:
                    (gone if thing["gone"] else here).append(
                        self._answer(thing, now) | {"distance_m": round(off, 3)})
            for rows in (here, gone):
                rows.sort(key=lambda one: one["distance_m"])
            return {"around": [round(float(v), 3) for v in middle], "within_m": within_m,
                    "things": here, "gone": gone}

    def changes(self, since: float) -> dict[str, Any]:
        """What happened after a time: things new, moved, gone, back or told of, and doors."""
        with self.lock:
            rows = [dict(one) for one in self.events if one["time"] > since]
            whole = len(self.events) < EVENTS or self.events[0]["time"] <= since
            return {"since": since, "changes": rows, "complete": whole}

    def all(self, now: float | None = None) -> list[dict[str, Any]]:
        now = clock.time() if now is None else now
        with self.lock:
            return [self._answer(thing, now) for thing in self.things.values()]

    def summary(self, room: str | None = None, around: Any = None, within_m: float = 1.5,
                most: int = 1500, now: float | None = None) -> str:
        """A room, what is around something, or the whole place, as a short text."""
        from .brief import summary

        with self.lock:
            return summary(self, room, around, within_m, most, now)

    def space(self, height_m: float = 1.2, step_m: float = 0.02, now: float | None = None) -> Any:
        """The free floor as it is known now, with `floor(...)` and `route(...)`."""
        from .space import Space

        with self.lock:
            return Space(self, height_m, step_m, now)

    def place_now(self, now: float | None = None) -> Place:
        """The place with its furniture where it was last seen, and without what is gone."""
        now = clock.time() if now is None else now
        with self.lock:
            pieces = {t["piece"]: t for t in self.things.values() if t["piece"] is not None}
            kept = []
            for index, piece in enumerate(self.place.things):
                thing = pieces.get(index)
                if not thing or thing["gone"]:
                    continue
                if not thing["moves"]:
                    kept.append(piece)
                    continue
                x, y, z = thing["position"]
                room = self.place.room_at(x, y, z)
                ground = self.place.ground(room.level) if room else 0.0
                kept.append(piece.model_copy(update={
                    "x": x, "z": z, "y": round(max(-0.5, y - piece.h / 2 - ground), 4),
                    "turn": round(_yaw(thing["rotation"]), 4),
                    "room": room.id if room else piece.room}))
            return self.place.model_copy(update={"things": tuple(kept)})

    def loose(self, now: float | None = None) -> list[dict[str, Any]]:
        """Everything but the furniture of the place file, with its color."""
        now = clock.time() if now is None else now
        with self.lock:
            return [self._answer(t, now) | {"tone": t["tone"]} for t in self.things.values()
                    if t["piece"] is None]

    def door_states(self, now: float | None = None) -> list[dict[str, Any]]:
        """Each opening with its last known state. Without a sighting, that of the place file."""
        now = clock.time() if now is None else now
        with self.lock:
            out = []
            for name, opening in zip(self.openings, self.place.openings, strict=True):
                seen = self.doors.get(name)
                out.append({"id": name, "kind": opening.kind,
                            "state": seen["state"] if seen else opening.state,
                            "age_s": round(max(0.0, now - seen["time"]), 1) if seen else None,
                            "source": seen["source"] if seen else "place file"})
            return out

    def _find(self, what: str) -> list[dict[str, Any]]:
        key = self.alias.get(what, what)
        if key in self.things:
            return [self.things[key]]
        word = what.strip().casefold()
        named = [t for t in self.things.values() if (t["name"] or "").casefold() == word]
        if named:
            return named
        kind = [t for t in self.things.values()
                if group(t["kind"]) == group(word) or t["kind"] == word]
        return kind or [t for t in self.things.values()
                        if word and word in (t["name"] or "").casefold().split()]

    def _middle(self, spot: Point | str) -> tuple[Any, str | None]:
        if not isinstance(spot, str):
            if len(spot) != 3:
                raise ValueError("a position has three numbers: x, y, z")
            return spot, None
        found = [t for t in self._find(spot) if t["position"]]
        if not found:
            raise ValueError(f"nobody knows where {spot!r} is")
        best = max(found, key=lambda t: (not t["gone"], t["last_seen"] or 0))
        return best["position"], best["id"]

    def _answer(self, thing: dict[str, Any], now: float) -> dict[str, Any]:
        sure, status = self._certainty(thing, now), self._status(thing, now)
        age = None if thing["last_seen"] is None else round(max(0.0, now - thing["last_seen"]), 1)
        facts = {}
        for name, fact in thing["facts"].items():
            old = max(0.0, now - fact["time"])
            if old <= STALE_S.get(name, math.inf):
                facts[name] = {"value": fact["value"], "source": fact["source"],
                               "age_s": round(old, 1)}
        out = {"id": thing["id"], "name": thing["name"], "kind": thing["kind"], "status": status,
               "position": None if status == "gone" else thing["position"],
               "rotation": thing["rotation"], "size": thing["size"], "room": self._room(thing),
               "on": thing["on"], "inside": thing["inside"], "last_seen": thing["last_seen"],
               "age_s": age, "certainty": round(sure, 3), "sd_m": round(thing["sd_m"], 3),
               "source": thing["source"], "facts": facts,
               "missing": [name for name in FACTS if name not in facts],
               "moves": [dict(move) for move in thing["moves"]]}
        if status == "gone":
            out |= {"was_at": thing["position"], "gone_since": thing["gone"]}
        elif thing["looks"]:
            out["looked_and_missed"] = len(thing["looks"])
        if thing["may_be"]:
            out["may_be"] = list(thing["may_be"])
        if thing["swapped"]:
            out["may_be_swapped_with"] = list(thing["swapped"])
        return out

    def _status(self, thing: dict[str, Any], now: float) -> str:
        if not thing["position"]:
            return "never seen"
        if thing["gone"]:
            return "gone"
        return "seen" if self._certainty(thing, now) >= LATELY else "not seen lately"

    def _there(self, thing: dict[str, Any], now: float) -> float:
        """The chance that a thing is still where it was last seen. It falls with time, faster
        for a kind that is moved often and for a thing that was, and with each look that missed."""
        if not thing["position"]:
            return 0.0
        usual = 3600 * self._usual_h(thing)
        watched = max(0.0, (thing["last_seen"] or 0) - (thing["first_seen"] or 0))
        # Time between two sightings can include long gaps with no camera coverage.
        # Bound its contribution so an old track cannot stay fresh indefinitely.
        base = usual + min(watched, usual * 0.25)
        old = max(0.0, now - (thing["last_seen"] or 0))
        stayed = STAYED * (base / (base + old)) ** (1 + thing["moved"])
        return stayed * thing["missed"] / (stayed * thing["missed"] + 1 - stayed)

    @staticmethod
    def _usual_h(thing: dict[str, Any]) -> float:
        return thing["moves_every_h"] or MOVES_H.get(group(thing["kind"]), OTHERWISE_H)

    def _certainty(self, thing: dict[str, Any], now: float) -> float:
        return self._there(thing, now) * thing["real"]

    def _room(self, thing: dict[str, Any]) -> str | None:
        if not thing["position"]:
            return None
        room = self.place.room_at(*thing["position"])
        return room.id if room else None

    # Which floor was looked at

    def _patches(self) -> dict[str, np.ndarray]:
        out = {}
        for room in self.place.rooms:
            x, z, w, d = room.box
            ground = self.place.ground(room.level)
            for i in range(int(x // 0.5), int((x + w) // 0.5) + 1):
                for j in range(int(z // 0.5), int((z + d) // 0.5) + 1):
                    if room.holds(i / 2 + 0.25, j / 2 + 0.25):
                        out[f"{room.level}:{i}:{j}"] = np.array(
                            [i / 2 + 0.25, ground + 0.8, j / 2 + 0.25])
        return out

    def _patch(self, at: Any) -> str:
        room = self.place.room_at(*map(float, at))
        return f"{room.level if room else 0}:{int(at[0] // 0.5)}:{int(at[2] // 0.5)}"

    def _look(self, now: float, eye: Eye | None) -> None:
        if eye is None or eye.fov[0] == 0 or not self.patches:
            return
        points = np.array(list(self.patches.values()))
        shown = eye.inside(points, sure=False)
        shown[shown] = eye.reaches(points[shown], [])
        for key in np.array(list(self.patches))[shown]:
            first = self.looked.get(str(key), [now])[0]
            self.looked[str(key)] = [first, now]

    def _looked_at(self) -> float:
        return round(sum(k in self.looked for k in self.patches) / max(1, len(self.patches)), 2)

    # Keeping

    def _known(self, name: str | None) -> None:
        if name and name != "robot" and name not in self.fixed and (
                self.alias.get(name, name) not in self.things):
            raise ValueError(f"nothing here is called {name!r}")

    def _event(self, when: float, key: str, what: str, **more: Any) -> None:
        kind = self.things[key]["kind"] if key in self.things else "door"
        self.events.append({"time": when, "id": key, "kind": kind, "what": what, **more})
        del self.events[:-EVENTS]

    def _adopt(self, now: float) -> None:
        """Start from the furniture that a scan put in the place file."""
        for index, piece in enumerate(self.place.things):
            thing = self._blank(piece.kind)
            level = next(r.level for r in self.place.rooms if r.id == piece.room)
            middle = round(self.place.ground(level) + piece.y + piece.h / 2, 4)
            thing |= {"piece": index, "position": [piece.x, middle, piece.z],
                      "size": [piece.w, piece.h, piece.d], "first_seen": now, "last_seen": now,
                      "rotation": _around(piece.turn), "source": "scan", "sources": ["scan"],
                      "real": 0.95}
            self.things[thing["id"]] = thing

    def save(self, soon: bool = False) -> None:
        """Write the file, if there is one. With `soon`, at most every five seconds."""
        if not self.path or soon and clock.monotonic() - self.saved < 5:
            return
        from .place import write_private

        with self.lock:
            write_private(self.path, json.dumps({
                "schema": SCHEMA, "place": self.place.name, "things": list(self.things.values()),
                "events": self.events, "doors": self.doors, "alias": self.alias,
                "looked": self.looked, "count": self.count}, separators=(",", ":")) + "\n")
            self.saved = clock.monotonic()

    def _load(self) -> None:
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8"))
            if kept["schema"] != SCHEMA:
                raise ValueError("it has another schema")
            if kept["place"] != self.place.name:
                raise ValueError(f"it belongs to {kept['place']!r}")
            self.things = {one["id"]: self._blank("thing") | one for one in kept["things"]}
            self.events, self.doors, self.alias = kept["events"], kept["doors"], kept["alias"]
            self.looked, self.count = kept["looked"], kept["count"]
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise ValueError(f"{self.path} is not a memory of this place: {error}") from None


def _read(model: type[Record], data: dict[str, Any]) -> Any:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        raise ValueError(problems(error)) from None


def _alike(thing: dict[str, Any], one: Seen | dict[str, Any]) -> float:
    """Logarithm of how much better the looks of two sightings fit one thing than two of a kind.
    Very low when they cannot be the same thing."""
    other = one.model_dump() if isinstance(one, Seen) else one
    if thing["name"] and other["name"]:
        return 8.0 if thing["name"].casefold() == other["name"].casefold() else -100.0
    score = 0.0
    different_kind = group(thing["kind"]) != group(other["kind"])
    if different_kind:
        score -= 4.0  # A detector sometimes gives a thing another word.
    if thing["size"] and other["size"]:
        # The same thing measured twice differs by about 15 %, two of a kind by about 30 %.
        off = np.log(np.sort(thing["size"]) / np.sort(other["size"]))
        # A replacement can occupy the same spot. When both the label and shape
        # disagree, proximity alone must not transfer the old identity and facts.
        if different_kind and np.linalg.norm(off) > 0.6:
            return -100.0
        score += float(np.clip((math.log(0.3 / 0.15) - off ** 2 * (
            1 / 0.15 ** 2 - 1 / 0.3 ** 2) / 4).sum() / 2, -6, 1.5))
    if thing["look"] and other["look"] and len(thing["look"]) == len(other["look"]):
        a, b = np.array(thing["look"]), np.array(other["look"])
        close = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        score += float(np.clip((close - 0.75) * 16, -8, 4))
    elif thing["tone"] and other["tone"]:
        # The same surface differs by about 18 of 255 between two lights, two things by about 60.
        off = np.array(thing["tone"], float) - np.array(other["tone"], float)
        score += float(np.clip((math.log(60 / 18) - off ** 2 * (
            1 / 18 ** 2 - 1 / 60 ** 2) / 4).sum() * 0.8, -8, 3.5))
    return score


def _bell(off: float, spread: float) -> float:
    return math.exp(-off * off / (2 * spread * spread)) / ((2 * math.pi) ** 1.5 * spread ** 3)


def _chance(odds: float) -> float:
    return 1 / (1 + math.exp(-min(50.0, max(-50.0, odds))))


def _area(corners: list[tuple[float, float]]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1]
                   for a, b in zip(corners, corners[1:] + corners[:1], strict=True))) / 2


def _around(turn: float) -> list[float]:
    return [round(math.cos(turn / 2), 6), 0.0, round(math.sin(turn / 2), 6), 0.0]


def _quaternion(one: Seen) -> list[float] | None:
    if one.rotation:
        size = math.hypot(*one.rotation)
        return [round(v / size, 6) for v in one.rotation]
    return None if one.turn is None else _around(one.turn)


def _yaw(rotation: Any) -> float:
    if not rotation:
        return 0.0
    w, x, y, z = rotation
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + x * x))
