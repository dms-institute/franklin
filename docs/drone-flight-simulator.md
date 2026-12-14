# Drone flight simulator (v0.2)

The Drones workspace links to a browser-local FPV simulator. The default is a generic,
estimated quadrotor with SI-unit rigid-body dynamics, gravity, drag, four
lagged rotor thrust states, angular inertia, a simulated rate controller and
simple ground contact. It starts at 1.2 m in hover. It is not calibrated to
a particular airframe, and is not a hardware control interface.

The CPU renderer uses a seeded procedural grass plane, sky, a reference grid
and a landing circle. The camera is attached to the body with a 10° downward
tilt and 90° horizontal field of view. A scene provider implements
`sample(x,y) -> [r,g,b]`; replacing this with a coherent 3D renderer, or adding
a scene generation step that produces persistent geometry, is the intended
extension. No generative AI model, GPU, network service, buildings or physical
camera calibration are required or included in v0.1.

## Browser

Open `/drones`, select **Flight simulator**, then Start. Use the sliders or
W/S, A/D, Up/Down and Q/E with focus outside the inputs. Reset restarts the
same deterministic seed. Export trace saves timestamped actions and states.

## External AI interface

From a checkout with Node 20+:

```sh
node src/physical_agent/hardware/static/drones/flight-jsonl.mjs
```

Send one JSON object per line; read one JSON response per line. The process is
local and does not access any drone, account, network service or hardware.
Commands:

- `{"op":"info","id":0}` — simulation parameters.
- `{"op":"reset","id":1,"seed":42,"width":160,"height":90}` — reset and capture.
- `{"op":"step","id":2,"action":{"throttle":0.5,"roll":0,"pitch":0,"yaw":0},"steps":6}` — advance exactly 6 ticks (0.05 s).
- `{"op":"observe","id":3,"camera":false}` — observe without advancing.

Throttle is 0–1; roll, pitch and yaw are dimensionless simulated angular-rate
requests in [-1,1]. The internal motor mixer and rate controller are part of
the simulated model. Physics timestep is fixed at 1/120 s. Each step may
advance 1–24 ticks. A response provides SI position, velocity, WXYZ attitude
quaternion (body to world), angular velocity, rotor thrusts, time and terminal
status. When requested, it also supplies row-major RGB8 bytes encoded as base64.
Reset after a terminal event. Width and height are bounded at 320×240.

For a Python policy, launch the Node subprocess and send requests using stdin;
decode the RGB image using base64 and reshape to height × width × 3.

```python
import base64, json, subprocess
import numpy as np

p = subprocess.Popen(
    ["node", "src/physical_agent/hardware/static/drones/flight-jsonl.mjs"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
)
def request(message):
    p.stdin.write(json.dumps(message) + "\n")
    p.stdin.flush()
    result = json.loads(p.stdout.readline())
    if not result["ok"]:
        raise ValueError(result["error"])
    return result

try:
    obs = request({"op": "reset", "seed": 42})
    frame = obs["camera"]
    pixels = np.frombuffer(base64.b64decode(frame["data"]), dtype=np.uint8)
    pixels = pixels.reshape(frame["height"], frame["width"], 3)
    # Replace this example hover action with a policy using pixels and state.
    obs = request({"op": "step", "action": {
        "throttle": 0.5, "roll": 0, "pitch": 0, "yaw": 0,
    }})
finally:
    p.terminate()
    p.wait()
```

No real-world flight, positioning, or hardware communications are implemented.
Limitations include approximate inertia and drag, no wind, no ground effect,
no rotor wash, no detailed contact geometry or camera lens distortion. The
existing aerial engineering adapters are unchanged. See the input contract below.

Run the deterministic tests:

```sh
node tests/unit/drone_flight_sim.mjs
```

## Airframe and impact lab

Choose **Saved configurator quad** or open the exported project JSON. Select
lift motors first, then enter the mass excluding selected profiles (include
the skids) and static thrust in N per motor for the selected motor, propeller
and pack. Reload after edits. JSON-lines reset also accepts a `design` project.
Reset without a design returns that interface to the generic demo.

The flight lab uses profile masses, the generated rotor coordinates and a
linear fraction of the entered static thrust. A centered rectangular plate
approximates the remaining mass. Each motor is a point at its hub. Roll and
pitch inertia use the plate plus four parallel-axis contributions. Yaw uses
their sum. Pack placement, propeller dynamics, voltage sag, controller behavior,
drag, motor lag and camera optics have no part-specific calibration.

Drone Small uses the v0.5.1 fit revision in designs/wren-4-v0.5. The first passing
layout in build.py has a 104 mm radius. BOM.csv identifies the combination
and README.md records the 183 g pack. Supply the **inclusive** mass, individual
motor mass and thrust. A motor KV rating cannot substitute for thrust data.
The fit prototype remains unpowered. Hover initialization rejects insufficient
thrust. A valid input set does not establish compatibility or airworthiness.

**Test flight** applies repeatable simulated inputs, then cuts simulated
thrust at eight seconds. The enlarged diagram follows the solver. At contact,
Franklin records vertical speed before clipping velocity. Use last contact
requires a nearly upright frame. The comparison is postprocessing, with no
feedback to flight termination, rebound, rotation or structural damage.

## Which skid should be tested first?

Use a rotated hexagonal baseline and a re-entrant candidate alongside the
branching prototype. A [printed TPU impact comparison](https://doi.org/10.1155/amse/1234886)
found high absorption for Hex-90 and relatively low peak force for Re-ent-0.
The [tree-core study](https://pmc.ncbi.nlm.nih.gov/articles/PMC11818837/)
reported improved specific absorption with branching order in quasi-static
sandwich compression. Neither establishes a winner for a small printed skid.

Compare complete pairs on the same inert fixture. Match installed mass,
stroke, material, orientation, conditioning and loading speed. Record print
settings, specimen ID, force and displacement calibration, repeat trials and
unloading separately. Retain the full raw record. For each comparison paste
the loading branch in mm,N from zero to the usable stroke, one point per
line. Use a common speed and no extrapolation. Reject a candidate that runs
out of stroke before comparing peak forces. Repeat at other orientations
and rates before generalizing.

The vertical screen integrates a piecewise linear loading curve F(x).
At the first stop, integral F dx = m v²/2 + mgx. With travel d the required
mean force is m v²/(2d) + mg. Remaining energy at the last sample implies
unresolved stopping load. A peak on a truncated curve is a lower bound.
Loading work includes recoverable energy. No dissipation or damage threshold
is inferred. Trace exports include model inputs, seed, commands and the last
valid comparison inputs. No empirical curves are bundled.
