# Drone flight simulator (v0.1)

The Drones workspace links to a browser-local FPV simulator. This is a generic,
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
existing aerial engineering adapters are unchanged. Future integration with a
specific Franklin sizing report requires validated parameter mapping.

Run the deterministic tests:

```sh
node tests/unit/drone_flight_sim.mjs
```
