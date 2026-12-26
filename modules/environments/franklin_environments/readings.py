# SPDX-License-Identifier: Apache-2.0
"""What the sensors of a place say now. A reading keeps its time, and an old one is called late.

Readings tell when people are at home, so they stay on this computer like the memory does."""

from __future__ import annotations

import json
import math
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .place import Place, Sensor, write_private

UNITS = {"temperature_c": "°C", "humidity_pct": "%", "power_w": "W", "flow_l_min": "L/min",
         "pressure_kpa": "kPa", "co2_ppm": "ppm", "level_pct": "%"}
YES_NO = frozenset({"leak", "smoke", "motion"})
DOOR = frozenset({"open", "ajar", "closed"})
KEPT = 500  # Readings kept for each sensor.
AHEAD_S = 60
SAVE_S = 30.0


class Readings:
    def __init__(self, place: Place, path: Path | None = None) -> None:
        self.sensors = {one.id: one for one in place.sensors}
        self.path, self.lock, self.saved = path, threading.Lock(), 0.0
        self.past: dict[str, list[list[Any]]] = {}
        if path and path.exists():
            try:
                kept = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as error:
                raise ValueError(f"{path} is damaged: {error}") from None
            self.past = {name: rows for name, rows in kept.items() if name in self.sensors}

    def put(self, readings: Iterable[dict[str, Any]], now: float | None = None
            ) -> list[dict[str, Any]]:
        """Take readings, each with `id`, `value` and, when it is not from now, `time`.

        All are checked before any is kept. Returns the ones that changed what is known now."""
        now = time.time() if now is None else now
        rows = [self._checked(one, now) for one in readings]
        fresh = []
        with self.lock:
            for name, when, value in rows:
                past = self.past.setdefault(name, [])
                if any(when == old[0] for old in past):
                    continue  # Sent twice.
                if not past or when > past[-1][0]:
                    fresh.append({"id": name, "value": value, "time": when})
                past.append([when, value])
                past.sort(key=lambda row: row[0])
                del past[:-KEPT]
            if self.path and time.monotonic() - self.saved > SAVE_S:
                self._save()
        return fresh

    def _checked(self, one: dict[str, Any], now: float) -> tuple[str, float, Any]:
        if not isinstance(one, dict) or not {"id", "value"} <= set(one) <= {"id", "value", "time"}:
            raise ValueError("a reading has an id, a value and, if it is not from now, a time")
        sensor, when, value = self.sensors.get(one["id"]), one.get("time", now), one["value"]
        if sensor is None:
            raise ValueError(f"there is no sensor {one['id']!r} in the place file")
        if isinstance(when, bool) or not isinstance(when, int | float) or not math.isfinite(when):
            raise ValueError(f"{sensor.id}: the time is in seconds since 1970")
        if when > now + AHEAD_S:
            raise ValueError(f"{sensor.id}: this reading is from the future")
        if sensor.measures == "door":
            right = value in DOOR if isinstance(value, str) else False
        elif sensor.measures in YES_NO:
            right = isinstance(value, bool)
        else:
            right = (isinstance(value, int | float) and not isinstance(value, bool)
                     and math.isfinite(value))
        if not right:
            raise ValueError(f"{sensor.id}: {value!r} is not a reading of {sensor.measures}")
        return sensor.id, float(when), value

    def _save(self) -> None:
        if self.path:
            write_private(self.path, json.dumps(self.past))
            self.saved = time.monotonic()

    def save(self) -> None:
        with self.lock:
            self._save()

    def now(self, now: float | None = None) -> list[dict[str, Any]]:
        """Every sensor with its last reading, how old that is, and what to make of it."""
        now = time.time() if now is None else now
        with self.lock:
            return [self._row(sensor, now) for sensor in self.sensors.values()]

    def _row(self, sensor: Sensor, now: float) -> dict[str, Any]:
        row: dict[str, Any] = {
            "id": sensor.id, "name": sensor.name, "measures": sensor.measures,
            "unit": sensor.unit or UNITS.get(sensor.measures, ""), "room": sensor.room,
            "part": sensor.part, "opening": sensor.opening, "value": None, "time": None,
            "age_s": None, "state": "never", "evidence": "missing"}
        if not self.past.get(sensor.id):
            return row
        when, value = self.past[sensor.id][-1]
        age = max(0.0, now - when)
        state = "ok"
        if sensor.measures in ("leak", "smoke"):
            state = "alarm" if value else "ok"
        elif sensor.measures not in YES_NO | {"door"}:
            if sensor.low is not None and value < sensor.low:
                state = "low"
            elif sensor.high is not None and value > sensor.high:
                state = "high"
        # An old reading says nothing about now. Without a rhythm nobody can tell, so its age
        # is given and it is not called fine.
        late = age > 2 * sensor.every_s if sensor.every_s else None
        return row | {"value": value, "time": when, "age_s": age, "last_state": state,
                      "state": "late" if late else state, "rhythm_known": late is not None,
                      "evidence": "reported"}

    def past_of(self, name: str, since: float = 0.0) -> list[dict[str, Any]]:
        if name not in self.sensors:
            raise ValueError(f"there is no sensor {name!r} in the place file")
        with self.lock:
            return [{"time": when, "value": value} for when, value in self.past.get(name, [])
                    if when > since]
