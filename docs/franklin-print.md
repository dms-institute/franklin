# Franklin Print v0.1

Franklin Print takes a part from CAD to a running print: CadQuery model →
STL/STEP → headless slicer → printer. v0.1 was tested end to end on a Bambu
Lab P1S (0.2 mm nozzle, AMS, PLA) over LAN on 2026-12-17.

## What is in v0.1

| Piece | Module |
|---|---|
| Prusa MK4 (input shaper) slicing with flattened PrusaSlicer system presets | `hardware/prusa_profiles.py`, `hardware/gcode.py` |
| Bambu P1S slicing (0.4 and 0.2 nozzle) with flattened Bambu Studio presets, including `include`d start/end G-code templates | `hardware/bambu_profiles.py` |
| Optional short start routine for quick test prints (`quick_start=True`) | `hardware/bambu_profiles.py` |
| Bambu LAN client: status, FTPS upload, start, stop. No extra dependencies | `hardware/bambu_lan.py` |
| Test parts: single-line ring, Drone XS 4023 test prop (not for flight) | `designs/test-ring`, `designs/drone-xs-prop-test` |

## Requirements

- PrusaSlicer 2.9 on `PATH` (`prusa-slicer`) for MK4.
- Bambu Studio 2.x extracted AppImage; set `BAMBU_STUDIO_ROOT` if it is not at
  `~/.local/opt/bambu-studio/squashfs-root`.
- Slicing calls go through the Franklin harness gate (`get_and_acknowledge()`
  or `FRANKLIN_HARNESS_ACK`).

## Connecting a Bambu printer

1. On the printer: Settings → Network → **LAN Only Mode** on, then
   **Developer Mode** on. Without Developer Mode, current firmware lets you read
   status and upload but rejects starting a print (`err_code 84033543`).
   LAN Only Mode disables Bambu Handy and cloud printing until turned off.
2. Note the IP, serial and LAN access code from the printer screen.
3. Save it once (stored in `~/.config/franklin/printers.json`, mode 600):

       from physical_agent.hardware import bambu_lan as b
       b.save_printer("p1s", "<ip>", "<serial>", "<access code>")

4. Use it:

       b.summary(b.status())          # state, temps, nozzle diameter, AMS trays
       name = b.upload("part.gcode.3mf")
       b.start_print(name, use_ams=True, bed_leveling=True)
       b.stop_print()

The TLS connection is pinned by checking the printer serial in its certificate
(Bambu printers use a private CA).

## Known limits

- Slice for the nozzle that is fitted; `status()` reports `nozzle_diameter`.
- Headless slicing produces no preview thumbnail.
- `start_print` maps AMS slot 1 only (`ams_mapping=[0]`).
- No web UI for LAN printing yet; this is the Python API.
- After `stop_print` the printer stays in FAILED until a new job starts or it
  is dismissed on screen.
