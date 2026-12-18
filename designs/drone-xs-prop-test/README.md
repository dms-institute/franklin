# Drone XS print-test propeller

**A test print. Do not fly it.** This checks the Franklin Print pipeline
(CAD → STL → PrusaSlicer → MK4 G-code) and how the hub fits the EX1404 1.5 mm
shaft. Fly the Gemfan 4023 props listed in the BOM.

- 4.0" × 2.3" pitch, 3 blades, 1.5 mm bore (+0.15 mm). The bore prints
  undersize, so ream it with a 1.5 mm drill.
- `out/drone_xs_prop_4023_cw_MK4IS_PETG.gcode` is set up for an MK4 with input
  shaping and a 0.4 mm nozzle. It uses Prusament PETG at 0.15 mm STRUCTURAL,
  with 3 perimeters, 100% infill, supports from the build plate and a 4 mm brim.
  The print takes about 18.5 min and about 3.3 g of filament.

## Bambu Lab P1S

`out/p1s/` holds ready-to-print `.gcode.3mf` files. Bambu Studio sliced them
headless with the official P1S presets, using the real P1S start/end routines
including the AMS filament load. They use 3 walls, 100% infill, tree supports
from the plate and a 4 mm outer brim, on the Textured PEI plate.

| File | Nozzle | Filament | Nozzle / bed | Time | Weight |
|---|---|---|---|---|---|
| `*_P1S_PETG.gcode.3mf` | 0.4 | Bambu PETG Basic, 0.12 mm layers | 255 / 70 °C | ~27 min | 2.7 g |
| `*_P1S_PLA.gcode.3mf` | 0.4 | Bambu PLA Basic, 0.12 mm layers | 220 / 55 °C | ~26 min | 2.8 g |
| `*_P1S-0.2_PLA.gcode.3mf` | 0.2 | Generic PLA, 0.10 mm layers | 220 / 55 °C | ~51 min | 2.7 g |

Each comes in `cw` and `ccw` versions; print 2 of each for a full set.
ArduPilot Quad-X spins front-right and back-left CCW, front-left and
back-right CW. Pick the file that matches the nozzle actually fitted
(Franklin Print reports it, see below). The files have no preview thumbnail.

### Send over LAN with Franklin Print

See `docs/franklin-print.md`. In short, with the printer in LAN Only Mode
and Developer Mode:

    from physical_agent.hardware import bambu_lan as b
    b.summary(b.status())                       # nozzle size, temps, AMS spools
    name = b.upload("designs/drone-xs-prop-test/out/p1s/drone_xs_prop_4023_cw_P1S-0.2_PLA.gcode.3mf")
    b.start_print(name, use_ams=True)           # AMS slot 1

Rebuild the P1S files:

    .venv/bin/python designs/drone-xs-prop-test/build.py --slice --printer p1s --material petg
    .venv/bin/python designs/drone-xs-prop-test/build.py --slice --printer p1s-0.2 --material pla --ccw

Rebuild (PrusaSlicer wrapper at `~/.local/bin/prusa-slicer`):

    .venv/bin/python designs/drone-xs-prop-test/build.py --slice          # CW
    .venv/bin/python designs/drone-xs-prop-test/build.py --slice --ccw    # CCW

Franklin's harness gate must be acknowledged first, with
`get_and_acknowledge()` or `FRANKLIN_HARNESS_ACK`.

## Checks after printing

1. Weigh it. The predicted weight is about 3.3 g with supports removed.
2. Measure the diameter against 101.6 mm and the hub height against 5.5 mm.
3. Check that it press-fits on the motor shaft and does not wobble when you
   spin it by hand.
4. Put it on an unpowered motor in the frame and check tip clearance against
   the fit report, which gives a 20.5 mm plan clearance at the arch.
5. Optional: run a static thrust test **at low throttle only, behind a shield**.
