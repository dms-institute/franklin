# Franklin Environments

Living digital twins of real places. One file describes a home, workshop or other small building: its rooms, its working parts, and what feeds each part. From that file Franklin Environments

- draws the place as a lit 3D plan that you can walk through,
- shows what stops when a breaker, valve or filter stops, and finds the parts that could explain several faults,
- works out circuit load, cable loss and airflow with Franklin Classical,
- lists service that is due, and every fact the file does not declare,
- reads 3D scans (GLB, OBJ, PLY, XYZ, LAS and RoomPlan files), and
- saves a MuJoCo scene with doors and drawers that move, for robot training.

Everything runs on your computer. The viewer listens on `127.0.0.1` only, stores nothing, and loads nothing from the internet.

## Start

Python 3.12 or later. From the root of this repository:

```sh
pip install ".[environments]"
franklin-environments serve            # the example house
franklin-environments serve workshop
franklin-environments serve my-place.json
```

Open the address it prints. The viewer needs a browser with WebGL 2.

The same answers without the viewer:

```sh
franklin-environments check house --json
franklin-environments cause house --failed l-kitchen l-living --working o-kitchen
franklin-environments export house house.zip    # needs Node 18 or later
```

Airflow uses Franklin Classical's gated solver. Run `franklin-environments rules`, read the rules, and accept them for your shell, or accept them in the viewer. Until then airflow is reported as missing. Everything else works.

## The place file

Lengths are metres. A room's `box` is its left edge, back edge, width and depth on the plan. A part's position `at` is a percentage of its room.

```json
{
 "schema": "franklin.environments.place.v1",
 "name": "My flat",
 "source": "Tape measure and the labels on the breaker panel, 25 December 2026",
 "ceiling_m": 2.5,
 "rooms": [{"id": "kitchen", "name": "Kitchen", "use": "kitchen", "box": [0, 0, 4, 3]}],
 "parts": [
  {"id": "panel", "name": "Breaker panel", "kind": "panel", "room": "kitchen", "at": [95, 50]},
  {"id": "b1", "name": "Kitchen breaker", "kind": "breaker", "room": "kitchen", "at": [95, 55],
   "fed_by": ["panel"], "volts": 120, "rating_a": 20},
  {"id": "kettle", "name": "Kettle outlet", "kind": "outlet", "room": "kitchen", "at": [40, 5],
   "fed_by": ["b1"], "watts": 1500, "run_m": 9, "awg": 12}
 ]
}
```

`fed_by` is what makes the file useful: it is how a fault is traced. `state` is `ok`, `broken` or `off`. `every_days` and `serviced` give service dates. `air` describes a fan, its curve and its filter. [`place.py`](franklin_environments/place.py) is the full definition, and the two files in [`examples`](franklin_environments/examples) use all of it.

From Python:

```python
from franklin_environments import load, report

print(report(load("my-place.json"))["circuits"])
```

## What the numbers mean

| Result | How it is made | Evidence |
| --- | --- | --- |
| Circuit load | Declared watts divided by declared volts, against 80% of the breaker rating | computed |
| Cable loss | Franklin Classical `WireLoop`, copper at 20 °C, resistive load | computed |
| Airflow, new and due filter | Franklin Classical `solve_airflow` on the declared fan curve and losses | computed |
| Airflow today | The same, assuming that the filter loads evenly with age | estimated |
| Anything not declared | Listed under `missing`, never filled in | missing |

`physical_validation` is always false. No result has been compared with a measured building. This is not an electrical inspection. The 80% and 3% limits come from the US National Electrical Code (NFPA 70), and other countries have other rules.

Rooms, doors and furniture read from a scan are recognized by software and need checking. The robot scene's shapes, weights and friction are typical values, not measurements of your things.

## Not there yet

Live sensor readings, water pressure, heat loss, several floors, and editing rooms in the viewer.

## Built on it

Franklin Home, a private home dashboard for things, food, repairs and service, was the first app and shares the drawing, scan and simulator code.

## Tests

```sh
pip install -e ".[environments,dev]"
pytest tests/unit/test_environments_*.py
```

## Licences

The code is Apache-2.0, like the rest of Franklin. The furniture and surfaces in `web/house.pack` are CC0. [`house-pack-sources.json`](franklin_environments/web/house-pack-sources.json) names each source.
