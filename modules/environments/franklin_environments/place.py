# SPDX-License-Identifier: Apache-2.0
"""The place file: what is there, where it is, what feeds it. Metres, plan view, z down the page."""

from __future__ import annotations

import json
import os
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
    # The corners of a room that is not a plain rectangle, in order around it. The box is then
    # the rectangle around them.
    outline: Annotated[tuple[tuple[Metres, Metres], ...], Field(max_length=40)] = ()
    level: Annotated[int, Field(ge=-5, le=20)] = 0
    # Whether it is kept warm. A yard is not, unless this says so.
    heated: bool | None = None

    @model_validator(mode="after")
    def check_outline(self) -> Room:
        if not self.outline:
            return self
        if len(self.outline) < 3 or _crossed(self.outline):
            raise ValueError(f"{self.id}: an outline goes around the room once, corner by corner")
        xs, zs = zip(*self.outline, strict=True)
        around = (min(xs), min(zs), max(xs) - min(xs), max(zs) - min(zs))
        if any(abs(a - b) > 0.02 for a, b in zip(around, self.box, strict=True)):
            raise ValueError(f"{self.id}: the box must be the rectangle around the outline: "
                             f"{[round(v, 3) for v in around]}")
        return self

    def corners(self) -> list[tuple[float, float]]:
        if self.outline:
            return list(self.outline)
        x, z, w, d = self.box
        return [(x, z), (x + w, z), (x + w, z + d), (x, z + d)]

    def holds(self, x: float, z: float) -> bool:
        """True when a point of the plan lies in this room."""
        inside, corners = False, self.corners()
        for (ax, az), (bx, bz) in zip(corners, corners[1:] + corners[:1], strict=True):
            if (az > z) != (bz > z) and x < (bx - ax) * (z - az) / (bz - az) + ax:
                inside = not inside
        return inside


class Pipe(Record):
    """The pipe that brings water to a part."""

    length_m: Annotated[float, Field(gt=0, le=2000)]
    bore_mm: Annotated[float, Field(gt=1, le=500)]  # Inside.
    roughness_mm: Annotated[float, Field(ge=0, le=5)]
    # The loss coefficients of its bends, tees and valves added up.
    fittings_k: Annotated[float, Field(ge=0, le=1000)] = 0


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
    # Water. `pressure_kpa` is the pressure above the air's that a main or pump holds.
    pipe: Pipe | None = None
    height_m: Annotated[float, Field(ge=-50, le=50)] | None = None  # Above its room's floor.
    pressure_kpa: Annotated[float, Field(ge=0, le=5000)] | None = None
    flow_l_min: Annotated[float, Field(ge=0, le=10000)] | None = None  # When it is open.
    needs_kpa: Positive | None = None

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
    id: Id | None = None
    level: Annotated[int, Field(ge=-5, le=20)] = 0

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


class Sheet(Record):
    """A printed sheet that still hangs or lies where a scan found it, so that a camera can find
    its own position from it. `rotation` (w, x, y, z) turns the sheet's axes into the place's:
    on the sheet x goes right and y up, and z comes out of the paper."""

    id: Annotated[int, Field(ge=1, le=200)]
    position: tuple[Metres, Metres, Metres]
    rotation: tuple[float, float, float, float]
    square_m: Annotated[float, Field(ge=0.01, le=2)]
    sd_m: Annotated[float, Field(ge=0, le=1)] | None = None


class Level(Record):
    """The height of a floor above the floor of level 0."""

    level: Annotated[int, Field(ge=-5, le=20)]
    name: Name
    y: Metres


class Stairs(Record):
    """A way between two levels. The feet are where someone stands before the first step and
    after the last one."""

    id: Id
    name: Name
    kind: Literal["stairs", "ramp", "lift"] = "stairs"
    rooms: tuple[Id, Id]
    feet: tuple[tuple[Metres, Metres], tuple[Metres, Metres]]
    width_m: Size
    steps: Annotated[int, Field(gt=0, le=100)] | None = None


Coefficient = Annotated[float, Field(ge=0, le=20)]
Celsius = Annotated[float, Field(ge=-90, le=60)]


class Shell(Record):
    """What keeps the heat in: watts lost through a square metre for each degree (U-values),
    how often the air is replaced, and the temperatures to work it out for."""

    wall_u: Coefficient | None = None
    window_u: Coefficient | None = None
    door_u: Coefficient | None = None
    roof_u: Coefficient | None = None
    floor_u: Coefficient | None = None
    air_changes_h: Annotated[float, Field(ge=0, le=100)] | None = None
    inside_c: Celsius | None = None
    outside_c: Celsius | None = None
    ground_c: Celsius | None = None


class Sensor(Record):
    """Something that sends readings. The readings themselves are never in this file."""

    id: Id
    name: Name
    measures: Literal["temperature_c", "humidity_pct", "power_w", "flow_l_min", "pressure_kpa",
                      "co2_ppm", "leak", "smoke", "motion", "door", "level_pct", "other"]
    room: Id
    at: tuple[Percent, Percent] | None = None
    part: Id | None = None  # What it is on.
    opening: Id | None = None  # The door or window it watches.
    unit: Annotated[str, Field(max_length=20)] = ""
    low: float | None = None
    high: float | None = None
    every_s: Positive | None = None  # How often it reports. Later than twice this is late.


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
    sheets: Annotated[tuple[Sheet, ...], Field(max_length=200)] = ()
    levels: Annotated[tuple[Level, ...], Field(max_length=26)] = ()
    stairs: Annotated[tuple[Stairs, ...], Field(max_length=60)] = ()
    shell: Shell | None = None
    sensors: Annotated[tuple[Sensor, ...], Field(max_length=500)] = ()

    def ground(self, level: int) -> float:
        """The height of a level's floor."""
        return next((one.y for one in self.levels if one.level == level), 0.0)

    def room_at(self, x: float, y: float, z: float) -> Room | None:
        """The room that holds a point: of the rooms there, the highest whose floor is below."""
        inside = [room for room in self.rooms
                  if room.holds(x, z) and self.ground(room.level) <= y + 0.3]
        return max(inside, key=lambda room: self.ground(room.level), default=None)

    @model_validator(mode="after")
    def check_links(self) -> Place:
        rooms = [room.id for room in self.rooms]
        parts = {part.id: part for part in self.parts}
        kept = [unit.id for room in self.rooms for unit in room.storage]
        for label, ids in (("room", rooms), ("part", [p.id for p in self.parts]),
                           ("storage", kept), ("air system", [a.id for a in self.air]),
                           ("opening", [o.id for o in self.openings if o.id]),
                           ("sheet", [str(s.id) for s in self.sheets]),
                           ("stairs", [s.id for s in self.stairs]),
                           ("sensor", [s.id for s in self.sensors]),
                           ("level", [str(one.level) for one in self.levels])):
            twice = sorted({one for one in ids if ids.count(one) > 1})
            if twice:
                raise ValueError(f"{label} ids used twice: {', '.join(twice)}")
        for a, first in enumerate(self.rooms):
            for second in self.rooms[a + 1:]:
                if first.level == second.level and _rooms_overlap(first, second):
                    raise ValueError(f"{first.name} and {second.name} overlap")
        heights = {one.level for one in self.levels}
        lone = sorted({room.level for room in self.rooms} - heights - {0})
        if lone:
            raise ValueError(f"levels: give the height of level {', '.join(map(str, lone))}")
        for way in self.stairs:
            for end, foot in zip(way.rooms, way.feet, strict=True):
                room = next((one for one in self.rooms if one.id == end), None)
                if room is None or not room.holds(*foot):
                    raise ValueError(f"{way.id}: its foot is not in the room {end!r}")
        for part in self.parts:
            if part.room not in rooms:
                raise ValueError(f"{part.id} is in an unknown room {part.room!r}")
            for feed in part.fed_by:
                if feed not in parts:
                    raise ValueError(f"{part.id} is fed by an unknown part {feed!r}")
        for thing in self.things:
            if thing.room not in rooms:
                raise ValueError(f"a {thing.kind} is in an unknown room {thing.room!r}")
        doors = {one.id for one in self.openings if one.id}
        for sensor in self.sensors:
            for what, name, known in (("room", sensor.room, rooms), ("part", sensor.part, parts),
                                      ("opening", sensor.opening, doors)):
                if name is not None and name not in known:
                    raise ValueError(f"{sensor.id} is on an unknown {what} {name!r}")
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


def _crossed(corners: tuple[tuple[float, float], ...]) -> bool:
    """True when two sides of an outline cross each other."""
    def side(a, b, c) -> float:  # noqa: ANN001
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    lines = list(zip(corners, corners[1:] + corners[:1], strict=True))
    return any(side(a, b, c) * side(a, b, d) < -1e-9 and side(c, d, a) * side(c, d, b) < -1e-9
               for i, (a, b) in enumerate(lines) for c, d in lines[i + 1:])


def _rooms_overlap(one: Room, two: Room) -> bool:
    """Rectangles are compared as they are. An outline is compared through points inside it."""
    if not _overlap(one.box, two.box):
        return False
    if not one.outline and not two.outline:
        return True
    x0, z0 = max(one.box[0], two.box[0]) + 0.05, max(one.box[1], two.box[1]) + 0.05
    x1 = min(one.box[0] + one.box[2], two.box[0] + two.box[2]) - 0.05
    z1 = min(one.box[1] + one.box[3], two.box[1] + two.box[3]) - 0.05
    across, down = (max(2, min(60, int((b - a) / 0.1) + 1)) for a, b in ((x0, x1), (z0, z1)))
    spots = ((x0 + (x1 - x0) * i / (across - 1), z0 + (z1 - z0) * j / (down - 1))
             for i in range(across) for j in range(down))
    # A single shared point can be rounding along a slanted wall. Several are an overlap.
    return sum(one.holds(*spot) and two.holds(*spot) for spot in spots) > 3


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


def write_private(path: Path, text: str) -> None:
    """Write a file whole, readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = path.with_name(path.name + ".part")
    part.unlink(missing_ok=True)
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(text)
    part.replace(path)
