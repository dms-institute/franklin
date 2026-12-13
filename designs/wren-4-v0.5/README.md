# Wren 4 v0.5.0 | Unpowered mechanical fit prototype

This revision replaces the one-piece custom plate with a printed hub, four interchangeable
arms and two interchangeable accessory trays. The project uses SI units internally and
millimetres for STEP and STL. Run from the Franklin root with the CAD extra installed.

    PYTHONPATH=src python designs/wren-4-v0.5/build.py /path/to/new-output-directory

## Unpowered fit sequence

1. Review checks.json and the frame STEP. Make one arm first. Use a hole gauge to
   measure the printed bores. Match the commercial motor drawing to the provisional
   9 mm square pattern, 2.3 mm bores and 6 mm central relief before making a set.
2. Place the hub above four arms. Pair each arm's two inner holes with one diagonal
   pair on the hub. Dry-fit two M3 through-fasteners per arm. Confirm each arm can
   be removed without disturbing the other three. Check the controller fastener
   envelopes against the inner edges of the arms.
3. Fit one tray above each end of the hub with its close pair of holes toward the
   center. The front tray is the camera location and the rear tray is for GPS.
   Use massless templates for this fit check. No camera clamp or antenna mount is qualified.
4. Check a 33 mm square controller template over the hub's 25.5 mm square hole pattern.
   Check screw-head clearance, isolators, lead bends and access to connectors on real parts.
   Keep the propellers and battery off the prototype. Stop at dry fit.

## Evidence and outstanding decisions

The CAD adapter checks through-hole volume and frame-body intersections. The layout
search checks coplanar nominal four-inch disks against each other, the hub rectangle and
the accessory strip. Its 3 mm and 10 mm margins are design assumptions. These checks
exclude blade flex, hardware, motor bells, electronics and wiring. STL meshes are fit
samples. PETG properties, root stiffness, fatigue, vibration and retention remain untested.
No measured thrust, propeller compatibility, center of gravity or flight evidence exists.

The BOM uses the seven recorded US catalog prices. Their subtotal is $153.83 before
hardware, printing, shipping and tax. No seller's stock or delivered price is confirmed.
The controller listing supports the nominal hole spacing but the seller suggests smaller
frames. Its electrical compatibility with this motor, analog camera and GPS remains open.
The stretch budget and the $150 ceiling are unmet. Ground radio, viewing equipment,
charger, tools and spares are outside the subtotal.
