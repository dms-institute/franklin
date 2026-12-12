"""Laboratory instrument adapters — declared, not wired.

Section 9's instrument list, expressed the same way Franklin's own adapter
registry expresses its capabilities: each row says what the instrument is for,
what interface would drive it, and whether it is present. None are present in
this checkout, and :func:`discover` says so rather than emulating.

The reason this file exists at all, given that nothing in it runs, is that the
Experiment interface needs somewhere to ask "is there a DAQ?" and get a truthful
no. A hardware backend that quietly fell through to the simulator would make
every prediction-versus-experiment comparison a comparison of the simulator
with itself, and the reality-correction loop would report perfect agreement
forever.
"""

from __future__ import annotations

import os
import shutil
from typing import Any

#: Environment variable naming a resource string for a VISA-style instrument.
RESOURCE_ENV_VAR = "FRANKLIN_NANO_INSTRUMENTS"

#: Each row: id, role, what it does, and the driver that would front it.
DECLARED: tuple[dict[str, str], ...] = (
    {
        "id": "awg",
        "role": "stimulus",
        "purpose": "render the drive waveform onto the cell's drive electrode",
        "driver": "pyvisa / SCPI arbitrary waveform generator",
    },
    {
        "id": "daq",
        "role": "acquisition",
        "purpose": "capture probe currents on all channels, time-aligned to the drive",
        "driver": "nidaqmx or comedi multichannel ADC",
    },
    {
        "id": "transimpedance",
        "role": "acquisition",
        "purpose": "hold each probe at virtual ground and convert its current to a voltage",
        "driver": "analogue front end; gain and bandwidth read from its calibration record",
    },
    {
        "id": "scope",
        "role": "acquisition",
        "purpose": "verify waveform fidelity at the cell, not at the generator",
        "driver": "pyvisa / SCPI oscilloscope",
    },
    {
        "id": "impedance_analyser",
        "role": "characterisation",
        "purpose": "measure the cell's impedance spectrum to compare against Level 3",
        "driver": "pyvisa / SCPI LCR meter",
    },
    {
        "id": "electrode_array",
        "role": "interface",
        "purpose": "the multi-electrode cell itself, with its channel map",
        "driver": "geometry and channel map read from the cell's fabrication record",
    },
    {
        "id": "thermal",
        "role": "conditions",
        "purpose": "hold and report cell temperature; transport is strongly temperature dependent",
        "driver": "PID controller over serial",
    },
    {
        "id": "pump",
        "role": "conditions",
        "purpose": "exchange the medium to change concentration without rebuilding the cell",
        "driver": "syringe pump over serial",
    },
    {
        "id": "microscope",
        "role": "structure",
        "purpose": "image the suspension so predicted structure can be checked directly",
        "driver": "camera capture with a calibrated scale",
    },
)


def discover() -> list[dict[str, Any]]:
    """Report every declared instrument and whether it is actually present."""

    resources = os.environ.get(RESOURCE_ENV_VAR, "")
    named = {item.strip() for item in resources.split(",") if item.strip()}
    has_visa = shutil.which("pyvisa-shell") is not None

    rows: list[dict[str, Any]] = []
    for entry in DECLARED:
        present = entry["id"] in named
        rows.append(
            {
                **entry,
                "status": "wired" if present else "missing",
                "detail": (
                    f"declared present via ${RESOURCE_ENV_VAR}"
                    if present
                    else (
                        f"not listed in ${RESOURCE_ENV_VAR}"
                        + ("" if has_visa else "; no VISA tooling on PATH either")
                    )
                ),
                #: No adapter in this module has been checked against a real
                #: instrument, so none may claim otherwise.
                "physical_validation": False,
            }
        )
    return rows


def summary() -> str:
    rows = discover()
    wired = [row for row in rows if row["status"] == "wired"]
    return f"{len(wired)} of {len(rows)} declared instruments wired"
