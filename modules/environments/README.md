# Franklin Environments

Living digital twins of real places. One file describes a home, workshop or other small building: its rooms, its working parts, and what feeds each part. From that file Franklin Environments

- draws the place as a lit 3D plan that you can walk through,
- shows what stops when a breaker, valve or filter stops, and finds the parts that could explain several faults,
- works out circuit load, cable loss and airflow with Franklin Classical,
- lists service that is due, and every fact the file does not declare,
- measures rooms from ordinary phone pictures of printed sheets,
- reads 3D scans (GLB, OBJ, PLY, XYZ, LAS and RoomPlan files), and
- saves a MuJoCo scene with doors and drawers that move, for robot training.

Everything runs on your computer. Unless you let a phone in, the app listens on `127.0.0.1` only. It loads nothing from the internet. Pictures stay in the computer's memory until it stops or you clear them, so save the place file to keep a result, or start with `--keep FOLDER`.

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

## Measure rooms with a phone

**Not yet tested in a real home.** So far this has only been tried with drawn pictures of a made-up flat. Check every size with a tape measure.

Plain walls give a camera nothing to hold on to, so the app prints sheets with codes on them. The black square on each sheet has a known size, which also gives the true scale. No depth sensor or graphics card is needed.

1. Select **Step by step**, then print the sheets at 100%, not "fit to page". Each room has its own set, marked with the room. Do not mix sets. Measure one black square with a ruler and enter its size.
2. Tape sheets flat: at least one on each wall, and one flat on the floor of at least one room, better every room. Put sheets where they can be seen through the doorway from the next room.
3. Open the app on the phone and tap **Record**. Walk along the walls and point across each room. The sheets tell the app which room it sees, and a square lights up for each sheet seen.
4. Tap **Stop**. The app works out the rooms and shows their sizes, or says what is still missing. **Record more** adds to what is there.
5. Check one wall with a tape measure. Wall colors are taken from around the sheets.

**Mark doors, windows and parts** adds those by tapping them in a picture. **Step by step** does the same work with single pictures and rooms that you choose.

Rooms must have four straight walls. Furniture is not recognized from pictures.

To use a phone as the camera, select **Use a phone** and scan the code it shows, or start with `franklin-environments serve --phone`. The phone must be on the same network. The connection needs the code but is not encrypted, so use a network you trust. Phones allow a live camera and installing as an app only over HTTPS. Without it, **Record** opens the phone's own camera app, and the video is read when you come back. If you have an HTTPS address that passes on to this computer, such as one from `tailscale serve`, give it with `--address https://…`.

With `--keep FOLDER` the code stays the same after a restart, so a phone stays let in. Measured places are written to that folder and the newest one opens at the next start. Pictures are never written.

`--open https://…` lets anyone who reaches that address use the app without a code. Every visitor has a separate scan that no other visitor can open. It is held in memory and removed two hours after its last use. Visitors see the example places, never yours, and what they measure stays on their own device.

An installed app opens without the computer and shows the place as last seen on that device. Changes and measuring need the computer.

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

Room sizes from pictures come with a "give or take" estimate from the calculation itself. They have been tested only with drawn pictures of a made-up flat, where they were within 5 cm, and not in a real room.

Rooms, doors and furniture read from a scan are recognized by software and need checking. The robot scene's shapes, weights and friction are typical values, not measurements of your things.

## Robot memory

Start a private instance with `franklin-environments serve my-place.json --memory ~/.local/state/franklin-places`.
Use the loopback address on the robot host. The server rejects combining memory with
`--open`. Keep the folder and any scene exports private. Use one writer per memory file.

For an embedded robot, use the Python API directly. This example uses a synthetic sighting
and an in-memory store. Replace the coordinates and camera calibration with measured values.

```python
from pathlib import Path
from time import time
from franklin_environments.memory import Memory
from franklin_environments.place import load

memory = Memory(load(Path("my-place.json")))
when = time()
result = memory.observe(
    time=when,
    camera={"position": [2, 1.5, 2.8], "forward": [0, -0.7, -1.8],
            "sd_m": 0.02, "sd_deg": 0.5},
    view={"fov_deg": [70, 55], "finds": ["cup"], "hit_rate": 0.8},
    seen=[{"kind": "cup", "position": [2, 0.8, 1], "size": [0.08, 0.1, 0.08]}],
)
cup_id = result["seen"][0]["id"]
print(memory.where(cup_id))
print(memory.near([2, 0.8, 1], within_m=0.5))
print(memory.changes(since=when - 1))
```

For a separate robot process, POST JSON to `http://127.0.0.1:8790/api/memory/<method>`
with `Content-Type: application/json`. Send the Python keyword arguments as one JSON object.

| Method | Example body |
| --- | --- |
| `observe` | `{"seen":[{"kind":"cup","position":[2,0.8,1]}]}` |
| `where` | `{"what":"cup"}` |
| `near` | `{"spot":[2,0.8,1],"within_m":0.5}` |
| `changes` | `{"since":1800000000}` |
| `summary` | `{"around":"cup-1","most":800}` |
| `floor` | `{"width_m":0.5,"height_m":1.2}` |
| `route` | `{"start":[1,0,2.5],"to":"hall","width_m":0.5}` |

Times are Unix seconds. Positions are centres in metres with Y up. For camera-relative
observations use `from_camera` in metres right, down and forward with a camera pose.
Omit `view` when coverage is unknown. A missed detection then carries no evidence of absence.
Use `where(what, now=None)` with an ID, name or kind. Check each answer's `age_s`,
`certainty` and `status` before using a historical position. Possible states are `seen`,
`not seen lately`, `gone` and `never seen`. Recheck the target before handling it.
For frequently handled objects such as cups and remotes, the default movement
interval is two hours. This is a working assumption. Set a per-item estimate
with `memory.tell(id=cup_id, moves_every_h=1)`. A long observation history adds
at most 25% to the interval. A stale position alone never proves absence.
An item is reported `gone` only after at least two separate looks missed it
and the chance that they all overlooked it is under 6%, however old the position is.
Looks from almost the same viewpoint count as one, and the needed spacing grows with distance.
`changes(since)` excludes events exactly at the cutoff. If `complete` is false, refresh
from `all` because older events have expired.

Use `locate` for camera pose and check for tracking loss. Without sheets or a prior pose,
the camera needs a unique fit to at least three known things. Two must be of a kind that
stays in place, or the three must stand on different things.
A loose object can help if it has no recorded moves, was seen within 15 minutes
and has certainty of at least 0.8. Send `up`, the way up as the camera's accelerometer feels it
(right, down, ahead), and a lost camera is found more often. If one picture is not enough, move
on, report each move with `step` and send the next picture: what was seen adds up.
A start is reported only if it is at least 97% certain and its standard error is under 25 cm.

Two things that look the same cannot be told apart by sight. After one of them may have moved,
both answers carry `may_be_swapped_with`. Their positions still hold; which is which does not.
`tell` with an id and a name or position settles it. The optional local detector
can be installed with `franklin-environments recognise --get`. The [detector manifest](franklin_environments/recognise.py)
identifies the COCO weights and checksum. Use `recognise` for one picture or `survey`
for a recording. Review uncertain detections with `questions` and `answer`.
The [service methods](franklin_environments/service.py) specify the full JSON fields.
To include loose things in MuJoCo, run
`franklin-environments export my-place.json scene.zip --memory path/to/memory-file.json`.

## Building and sensor example

Run `franklin-environments serve townhouse` for a synthetic multi-level place with
stairs, irregular rooms, editable walls, sensors, water pressure and heat loss.
Send readings to `/api/readings` using the [sensor examples](../../tests/unit/test_environments_flows.py).
The estimates and robot trials are simulations. Physical validation remains outstanding.

## Experimental: rooms made of math shapes

[A small made-up room](franklin_environments/shapes/README.md) where each object is one formula, used both for the picture and for touch in MuJoCo. It looks simpler than the main view and does not replace it.

## Built on it

Franklin Home, a private home dashboard for things, food, repairs and service, was the first app and shares the drawing, scan and simulator code.

## Tests

```sh
pip install -e ".[environments,dev]"
pytest tests/unit/test_environments_*.py
```

## Licences

The code is Apache-2.0, like the rest of Franklin. The furniture and surfaces in `web/house.pack` are CC0. [`house-pack-sources.json`](franklin_environments/web/house-pack-sources.json) names each source.
