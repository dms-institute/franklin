# SPDX-License-Identifier: Apache-2.0
"""The place file: what is there, where it is, what feeds it. Metres, plan view, z down the page."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SCHEMA = "franklin.environments.place.v1"
Name = Annotated[str, Field(min_length=1, max_length=80)]
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,59}$")]
Metres = Annotated[float, Field(ge=-500, le=500)]
Size = Annotated[float, Field(gt=0, le=200)]
Percent = Annotated[float, Field(ge=0, le=100)]
Positive = Annotated[float, Field(gt=0)]

Use = Literal[
    "living", "kitchen", "bed", "bath", "laundry", "garage", "office", "dining", "hall", "yard",
    "plain",
]
Layer = Literal["power", "water", "air"]
# What each kind of part belongs to. A kind says how a part is drawn and grouped, nothing about
# its size, load or age: those are declared for each part or reported as missing.
KINDS: dict[str, Layer] = {
    "supply": "power", "panel": "power", "breaker": "power", "light": "power", "outlet": "power",
    "appliance": "power", "machine": "power", "server": "power", "charger": "power",
    "battery": "power", "alarm": "power", "door": "power", "camera": "power",
    "main": "water", "pump": "water", "heater": "water", "sink": "water", "toilet": "water",
    "shower": "water", "washer": "water", "tap": "water", "waterfilter": "water",
    "sprinkler": "water",
    "furnace": "air", "airhandler": "air", "ac": "air", "filter": "air", "vent": "air",
    "thermostat": "air", "fan": "air", "compressor": "air", "gas": "air",
}
THINGS = frozenset({
    "bed", "sofa", "armchair", "chair", "office chair", "stool", "dining table", "desk",
    "coffee table", "side table", "nightstand", "dresser", "cabinet", "tv stand", "wardrobe",
    "bookcase", "counter", "wall cabinet", "shelf", "fridge", "stove", "washer", "toilet", "bath",
    "shower", "sink", "television", "picture", "radiator", "floor lamp", "plant", "bin", "box",
    "monitor", "laptop", "lamp", "microwave", "kettle", "bottle", "vase", "books", "tap", "mirror",
    "rug", "object",
})


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class Storage(Record):
    """Something things are kept in. The box is a percentage of the room."""

    id: Id
    name: Name
    kind: Literal["cabinet", "drawers", "fridge", "freezer", "pantry", "box"]
    box: tuple[Percent, Percent, Percent, Percent]


class Room(Record):
    id: Id
    name: Name
    use: Use = "plain"
    box: tuple[Metres, Metres, Size, Size]
    floor: Literal["wood", "tile", "stone"] = "wood"
    storage: tuple[Storage, ...] = ()
    # The color of the walls, when somebody measured or chose it.
    paint: Annotated[str, Field(pattern=r"^#[0-9a-f]{6}$")] | None = None
    # True when the openings and things in it were read from a scan. Nothing is then invented.
    scanned: bool = False


class Part(Record):
    """One working part. Every number is declared by whoever wrote the file."""

    id: Id
    name: Name
    kind: str
    room: Id
    at: tuple[Percent, Percent]
    fed_by: tuple[Id, ...] = ()
    state: Literal["ok", "broken", "off"] = "ok"
    detail: Annotated[str, Field(max_length=300)] = ""
    every_days: Annotated[int, Field(gt=0, le=36500)] | None = None
    serviced: date | None = None
    watts: Annotated[float, Field(ge=0)] | None = None
    volts: Positive | None = None
    rating_a: Positive | None = None
    # One way length of the cable that feeds this part, and its gauge.
    run_m: Positive | None = None
    awg: int | None = None

    @model_validator(mode="after")
    def check_kind(self) -> Part:
        if self.kind not in KINDS:
            raise ValueError(f"{self.id}: unknown kind {self.kind!r}; use one of {sorted(KINDS)}")
        return self

    @property
    def layer(self) -> Layer:
        return KINDS[self.kind]


class FanPointIn(Record):
    flow_m3_s: Annotated[float, Field(ge=0)]
    pressure_pa: Annotated[float, Field(ge=0)]
    input_power_w: Annotated[float, Field(ge=0)]


class AirSystem(Record):
    """A fan pulling air through a filter. Losses are Pa per (m3/s)^2, as in Franklin Classical."""

    id: Id
    name: Name
    source: Name
    fan: Id
    filter: Id
    curve: Annotated[tuple[FanPointIn, ...], Field(min_length=2)]
    inlet_loss: Positive
    duct_loss: Annotated[float, Field(ge=0)]
    filter_loss_clean: Annotated[float, Field(ge=0)]
    filter_loss_due: Annotated[float, Field(ge=0)]
    needs_m3_s: Positive | None = None


class Opening(Record):
    """A door or window found by a scan, on the wall `axis` = `c`, from `a` to `b`."""

    axis: Literal["x", "z"]
    c: Metres
    a: Metres
    b: Metres
    y0: Annotated[float, Field(ge=0, le=10)]
    y1: Annotated[float, Field(ge=0, le=10)]
    kind: Literal["need", "back", "wide", "patio", "window", "garage"]
    state: Literal["open", "ajar", "closed"]
    hinge: Literal["a", "b"] | None = None
    into: Literal[-1, 1] | None = None
    swing: Annotated[float, Field(ge=0, le=3.2)] | None = None

    @model_validator(mode="after")
    def check_size(self) -> Opening:
        if self.b <= self.a or self.y1 <= self.y0:
            raise ValueError("an opening must have a width and a height")
        return self


class Thing(Record):
    """A piece found by a scan. `turn` is in radians."""

    kind: str
    room: Id
    x: Metres
    z: Metres
    y: Annotated[float, Field(ge=-0.5, le=10)]
    w: Annotated[float, Field(ge=0.005, le=12)]
    d: Annotated[float, Field(ge=0.005, le=12)]
    h: Annotated[float, Field(ge=0.005, le=12)]
    turn: Annotated[float, Field(ge=-7, le=7)] = 0
    on: bool = False
    hung: bool = False
    back: bool = False
    tone: tuple[Annotated[int, Field(ge=0, le=255)], ...] | None = None

    @model_validator(mode="after")
    def check(self) -> Thing:
        if self.kind not in THINGS:
            raise ValueError(f"unknown thing {self.kind!r}")
        if self.tone is not None and len(self.tone) != 3:
            raise ValueError("a tone has three numbers")
        return self


class Place(Record):
    schema_: Literal["franklin.environments.place.v1"] = Field(alias="schema")
    name: Name
    source: Annotated[str, Field(min_length=1, max_length=600)]
    ceiling_m: Annotated[float, Field(ge=1.8, le=6)]
    rooms: Annotated[tuple[Room, ...], Field(min_length=1, max_length=40)]
    parts: Annotated[tuple[Part, ...], Field(max_length=2000)] = ()
    air: tuple[AirSystem, ...] = ()
    openings: Annotated[tuple[Opening, ...], Field(max_length=500)] = ()
    things: Annotated[tuple[Thing, ...], Field(max_length=2000)] = ()

    @model_validator(mode="after")
    def check_links(self) -> Place:
        rooms = [room.id for room in self.rooms]
        parts = {part.id: part for part in self.parts}
        kept = [unit.id for room in self.rooms for unit in room.storage]
        for label, ids in (("room", rooms), ("part", [p.id for p in self.parts]),
                           ("storage", kept), ("air system", [a.id for a in self.air])):
            twice = sorted({one for one in ids if ids.count(one) > 1})
            if twice:
                raise ValueError(f"{label} ids used twice: {', '.join(twice)}")
        for a, first in enumerate(self.rooms):
            for second in self.rooms[a + 1:]:
                if _overlap(first.box, second.box):
                    raise ValueError(f"{first.name} and {second.name} overlap")
        for part in self.parts:
            if part.room not in rooms:
                raise ValueError(f"{part.id} is in an unknown room {part.room!r}")
            for feed in part.fed_by:
                if feed not in parts:
                    raise ValueError(f"{part.id} is fed by an unknown part {feed!r}")
        for thing in self.things:
            if thing.room not in rooms:
                raise ValueError(f"a {thing.kind} is in an unknown room {thing.room!r}")
        for system in self.air:
            for end in (system.fan, system.filter):
                if end not in parts:
                    raise ValueError(f"{system.id} names an unknown part {end!r}")
        _refuse_loops(parts)
        return self

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True, exclude_defaults=True) | {
            "schema": SCHEMA
        }


def _overlap(a: tuple[float, ...], b: tuple[float, ...], slack: float = 0.05) -> bool:
    return (min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > slack
            and min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > slack)


def _refuse_loops(parts: dict[str, Part]) -> None:
    """Remove parts whose feeds are all settled until none are left. What stays is a loop."""
    left = {name: set(part.fed_by) for name, part in parts.items()}
    while ready := [name for name, feeds in left.items() if not feeds]:
        for name in ready:
            del left[name]
        for feeds in left.values():
            feeds.difference_update(ready)
    if left:
        raise ValueError(f"these parts feed each other in a loop: {', '.join(sorted(left))}")


def problems(error: ValidationError) -> str:
    """A pydantic error in one readable line for each fault."""
    lines = []
    for fault in error.errors():
        where = ".".join(str(step) for step in fault["loc"])
        words = fault["msg"].removeprefix("Value error, ")
        lines.append(f"{where}: {words}" if where else words)
    return "\n".join(lines)


def parse(data: Any) -> Place:
    try:
        return Place.model_validate(data)
    except ValidationError as error:
        raise ValueError(problems(error)) from None


def load(path: str | Path) -> Place:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not a place file: {error}") from None
    return parse(data)


def save(place: Place, path: str | Path) -> None:
    text = json.dumps(place.as_dict(), indent=1, ensure_ascii=False)
    Path(path).write_text(text + "\n", encoding="utf-8")
