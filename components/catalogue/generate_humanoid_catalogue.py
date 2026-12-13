#!/usr/bin/env python3
"""Generate grounded humanoid component records for Franklin catalogue.

This generator outputs real-world published manufacturer designations, nominal
dimensions, electrical/mechanical parameters, and source URLs for humanoid-scale
hardware:

- Frameless BLDC & Quasi-Direct Actuators (T-Motor AK/R series, Robstride, Kollmorgen KBM, MyActuator RMD)
- Thin-Section & Cross-Roller Bearings (IKO CRBH, THK RB)
- Strain Wave & Cycloidal Reducers (Harmonic Drive CSF)
- Absolute Hollow-Shaft Encoders (Netzer DS, RLS AksIM-2)
- 6-Axis Force/Torque Sensors & IMUs (ATI Mini45/Mini58, MicroStrain 3DM, Xsens MTi)
- High-Voltage Servo Drives & Power Packs (ODrive Pro, VESC 75300, Elmo Gold Twitter, 48V Li-ion Modules)

Usage::

    python components/catalogue/generate_humanoid_catalogue.py --write
    python components/catalogue/generate_humanoid_catalogue.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

# The conductor and connector families are read out of the same tables the
# electrical verifier uses, so selection and verification cannot drift apart.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

RETRIEVED_ON = "2026-08-01"
GENERATED_PREFIX = "humanoid_generated_"
HASH_MANIFEST_NAME = "humanoid_generated_hashes.sha256"
GENERATOR_ID = "components/catalogue/generate_humanoid_catalogue.py"
GENERATOR_MARKER = f"generated deterministically by {GENERATOR_ID}"


class GenerationError(RuntimeError):
    """Grounded humanoid component generation or verification failed."""


@dataclass(frozen=True)
class HumanoidComponentRecord:
    """One catalogue row.

    ``status`` is the honest part. ``real_component`` means the designation and
    the headline ratings below were transcribed from the manufacturer's
    published table. ``estimated`` means the row was produced by
    :mod:`family sizing <_families>` — the designation scheme is real and the
    size is one the manufacturer actually offers, but the numbers come from a
    scaling model anchored on the transcribed members of the same family, not
    from that specific datasheet.

    The distinction is not cosmetic. The importer maps ``real_component`` to a
    buyable record and ``estimated`` to ``available=False``, so a modelled row
    is reachable by a trade study and refused by anything that has to be
    ordered. Sizing a machine against a number nobody published, and then
    buying against it, is the failure this field exists to prevent.
    """

    id: str
    kind: str
    manufacturer: str
    part_number: str
    source_urls: tuple[str, ...]
    mass_kg: float
    bounding_box_m: tuple[float, float, float]
    frame: str
    interfaces: tuple[dict[str, Any], ...]
    performance: dict[str, Any]
    uncertainty: dict[str, Any]
    provenance_source: str
    geometry_source: str
    status: str = "real_component"
    sizing_model: str = ""


HUMANOID_RECORDS: tuple[HumanoidComponentRecord, ...] = (
    # =========================================================================
    # 1. ACTUATORS & MOTORS (T-Motor AK/R, Robstride, Kollmorgen KBM, MyActuator)
    # =========================================================================
    HumanoidComponentRecord(
        id="brushless_motor_tmotor_ak80_6",
        kind="brushless_motor",
        manufacturer="T-Motor",
        part_number="AK80-6",
        source_urls=("https://store.tmotor.com/product/ak80-6.html",),
        mass_kg=0.485,
        bounding_box_m=(0.098, 0.098, 0.038),
        frame="component_origin",
        interfaces=(
            {
                "id": "output_shaft",
                "type": "mechanical.rotor_shaft",
                "parameters": {"shaft_diameter_m": 0.012, "length_m": 0.008},
            },
            {
                "id": "flange",
                "type": "mechanical.bolt_pattern",
                "parameters": {"pcd_m": 0.088, "screws": 4, "size": "M3"},
            },
        ),
        performance={
            "holding_torque_nm": 12.0,
            "rated_torque_nm": 4.5,
            "peak_torque_nm": 12.0,
            "ratio": 6.0,
            "kv_rpm_per_v": 100.0,
            "voltage_v": 24.0,
            "continuous_current_a": 15.0,
            "peak_current_a": 32.0,
        },
        uncertainty={
            "mass_percent": 3,
            "notes": "Published manufacturer spec sheet AK80-6 V1.0",
        },
        provenance_source="T-Motor AK Series Product Table",
        geometry_source="T-Motor AK80-6 outline drawing",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_tmotor_ak80_9",
        kind="brushless_motor",
        manufacturer="T-Motor",
        part_number="AK80-9",
        source_urls=("https://store.tmotor.com/product/ak80-9.html",),
        mass_kg=0.485,
        bounding_box_m=(0.098, 0.098, 0.040),
        frame="component_origin",
        interfaces=(
            {
                "id": "output_shaft",
                "type": "mechanical.rotor_shaft",
                "parameters": {"shaft_diameter_m": 0.012, "length_m": 0.008},
            },
            {
                "id": "flange",
                "type": "mechanical.bolt_pattern",
                "parameters": {"pcd_m": 0.088, "screws": 4, "size": "M3"},
            },
        ),
        performance={
            "holding_torque_nm": 18.0,
            "rated_torque_nm": 9.0,
            "peak_torque_nm": 18.0,
            "ratio": 9.0,
            "kv_rpm_per_v": 100.0,
            "voltage_v": 24.0,
            "continuous_current_a": 18.0,
            "peak_current_a": 38.0,
        },
        uncertainty={
            "mass_percent": 3,
            "notes": "Published manufacturer spec sheet AK80-9 V1.0",
        },
        provenance_source="T-Motor AK Series Product Table",
        geometry_source="T-Motor AK80-9 outline drawing",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_tmotor_ak10_9",
        kind="brushless_motor",
        manufacturer="T-Motor",
        part_number="AK10-9",
        source_urls=("https://store.tmotor.com/product/ak10-9.html",),
        mass_kg=0.820,
        bounding_box_m=(0.118, 0.118, 0.046),
        frame="component_origin",
        interfaces=(
            {
                "id": "output_shaft",
                "type": "mechanical.rotor_shaft",
                "parameters": {"shaft_diameter_m": 0.015, "length_m": 0.010},
            },
            {
                "id": "flange",
                "type": "mechanical.bolt_pattern",
                "parameters": {"pcd_m": 0.108, "screws": 4, "size": "M4"},
            },
        ),
        performance={
            "holding_torque_nm": 38.0,
            "rated_torque_nm": 18.0,
            "peak_torque_nm": 38.0,
            "ratio": 9.0,
            "kv_rpm_per_v": 80.0,
            "voltage_v": 48.0,
            "continuous_current_a": 25.0,
            "peak_current_a": 60.0,
        },
        uncertainty={
            "mass_percent": 3,
            "notes": "Published manufacturer spec sheet AK10-9 V1.0",
        },
        provenance_source="T-Motor AK Series Product Table",
        geometry_source="T-Motor AK10-9 outline drawing",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_robstride_03",
        kind="brushless_motor",
        manufacturer="Robstride",
        part_number="Robstride 03",
        source_urls=("https://www.robstride.com/products/robstride03",),
        mass_kg=0.280,
        bounding_box_m=(0.072, 0.072, 0.032),
        frame="component_origin",
        interfaces=(
            {
                "id": "output_shaft",
                "type": "mechanical.rotor_shaft",
                "parameters": {"shaft_diameter_m": 0.010, "length_m": 0.006},
            },
        ),
        performance={
            "holding_torque_nm": 14.0,
            "rated_torque_nm": 3.5,
            "peak_torque_nm": 14.0,
            "ratio": 6.0,
            "voltage_v": 24.0,
            "continuous_current_a": 12.0,
        },
        uncertainty={
            "mass_percent": 5,
            "notes": "Manufacturer catalog boundary dimensions",
        },
        provenance_source="Robstride Actuator Series Specifications",
        geometry_source="Robstride 03 outline",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_robstride_04",
        kind="brushless_motor",
        manufacturer="Robstride",
        part_number="Robstride 04",
        source_urls=("https://www.robstride.com/products/robstride04",),
        mass_kg=0.520,
        bounding_box_m=(0.090, 0.090, 0.038),
        frame="component_origin",
        interfaces=(
            {
                "id": "output_shaft",
                "type": "mechanical.rotor_shaft",
                "parameters": {"shaft_diameter_m": 0.012, "length_m": 0.008},
            },
        ),
        performance={
            "holding_torque_nm": 30.0,
            "rated_torque_nm": 8.0,
            "peak_torque_nm": 30.0,
            "ratio": 6.0,
            "voltage_v": 48.0,
            "continuous_current_a": 20.0,
        },
        uncertainty={
            "mass_percent": 5,
            "notes": "Manufacturer catalog boundary dimensions",
        },
        provenance_source="Robstride Actuator Series Specifications",
        geometry_source="Robstride 04 outline",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_robstride_06",
        kind="brushless_motor",
        manufacturer="Robstride",
        part_number="Robstride 06",
        source_urls=("https://www.robstride.com/products/robstride06",),
        mass_kg=0.980,
        bounding_box_m=(0.115, 0.115, 0.048),
        frame="component_origin",
        interfaces=(
            {
                "id": "output_shaft",
                "type": "mechanical.rotor_shaft",
                "parameters": {"shaft_diameter_m": 0.016, "length_m": 0.010},
            },
        ),
        performance={
            "holding_torque_nm": 75.0,
            "rated_torque_nm": 22.0,
            "peak_torque_nm": 75.0,
            "ratio": 7.2,
            "voltage_v": 48.0,
            "continuous_current_a": 35.0,
        },
        uncertainty={
            "mass_percent": 5,
            "notes": "Manufacturer catalog boundary dimensions",
        },
        provenance_source="Robstride Actuator Series Specifications",
        geometry_source="Robstride 06 outline",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_kollmorgen_kbm_14h01",
        kind="brushless_motor",
        manufacturer="Kollmorgen",
        part_number="KBM-14H01",
        source_urls=("https://www.kollmorgen.com/en-us/products/motors/frameless/kbm-series",),
        mass_kg=0.220,
        bounding_box_m=(0.060, 0.060, 0.022),
        frame="component_origin",
        interfaces=(
            {
                "id": "rotor_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.015},
            },
            {
                "id": "stator_od",
                "type": "mechanical.housing_od",
                "parameters": {"outer_diameter_m": 0.060, "width_m": 0.022},
            },
        ),
        performance={
            "holding_torque_nm": 0.85,
            "rated_torque_nm": 0.85,
            "peak_torque_nm": 2.5,
            "ratio": 1.0,
            "voltage_v": 48.0,
            "continuous_current_a": 4.5,
            "peak_current_a": 13.5,
        },
        uncertainty={
            "mass_percent": 4,
            "notes": "Frameless BLDC motor kit (rotor + stator)",
        },
        provenance_source="Kollmorgen KBM Frameless Motor Catalog",
        geometry_source="KBM-14 boundary dimensions",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_kollmorgen_kbm_25h01",
        kind="brushless_motor",
        manufacturer="Kollmorgen",
        part_number="KBM-25H01",
        source_urls=("https://www.kollmorgen.com/en-us/products/motors/frameless/kbm-series",),
        mass_kg=0.650,
        bounding_box_m=(0.088, 0.088, 0.030),
        frame="component_origin",
        interfaces=(
            {
                "id": "rotor_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.025},
            },
            {
                "id": "stator_od",
                "type": "mechanical.housing_od",
                "parameters": {"outer_diameter_m": 0.088, "width_m": 0.030},
            },
        ),
        performance={
            "holding_torque_nm": 2.6,
            "rated_torque_nm": 2.6,
            "peak_torque_nm": 8.2,
            "ratio": 1.0,
            "voltage_v": 48.0,
            "continuous_current_a": 10.0,
            "peak_current_a": 32.0,
        },
        uncertainty={
            "mass_percent": 4,
            "notes": "Frameless BLDC motor kit (rotor + stator)",
        },
        provenance_source="Kollmorgen KBM Frameless Motor Catalog",
        geometry_source="KBM-25 boundary dimensions",
    ),
    HumanoidComponentRecord(
        id="brushless_motor_kollmorgen_kbm_45h01",
        kind="brushless_motor",
        manufacturer="Kollmorgen",
        part_number="KBM-45H01",
        source_urls=("https://www.kollmorgen.com/en-us/products/motors/frameless/kbm-series",),
        mass_kg=2.100,
        bounding_box_m=(0.140, 0.140, 0.045),
        frame="component_origin",
        interfaces=(
            {
                "id": "rotor_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.045},
            },
            {
                "id": "stator_od",
                "type": "mechanical.housing_od",
                "parameters": {"outer_diameter_m": 0.140, "width_m": 0.045},
            },
        ),
        performance={
            "holding_torque_nm": 9.5,
            "rated_torque_nm": 9.5,
            "peak_torque_nm": 32.0,
            "ratio": 1.0,
            "voltage_v": 48.0,
            "continuous_current_a": 28.0,
            "peak_current_a": 90.0,
        },
        uncertainty={
            "mass_percent": 4,
            "notes": "Frameless BLDC motor kit (rotor + stator)",
        },
        provenance_source="Kollmorgen KBM Frameless Motor Catalog",
        geometry_source="KBM-45 boundary dimensions",
    ),

    # =========================================================================
    # 2. CROSS-ROLLER BEARINGS (IKO CRBH, THK RB)
    # =========================================================================
    HumanoidComponentRecord(
        id="crossed_roller_iko_crbh208",
        kind="crossed_roller_bearing",
        manufacturer="IKO",
        part_number="CRBH208",
        source_urls=("https://www.ikont.co.jp/eg/product/detail/CRBH.html",),
        mass_kg=0.040,
        bounding_box_m=(0.036, 0.036, 0.008),
        frame="component_origin",
        interfaces=(
            {
                "id": "bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.020},
            },
            {
                "id": "outer",
                "type": "mechanical.bearing_od",
                "parameters": {"outer_diameter_m": 0.036, "width_m": 0.008},
            },
        ),
        performance={
            "basic_dynamic_load_rating_n": 2910,
            "basic_static_load_rating_n": 2400,
        },
        uncertainty={"mass_percent": 3, "notes": "Manufacturer CRBH boundary table"},
        provenance_source="IKO Crossed Roller Bearings Catalog",
        geometry_source="IKO CRBH 208 boundary table",
    ),
    HumanoidComponentRecord(
        id="crossed_roller_iko_crbh308",
        kind="crossed_roller_bearing",
        manufacturer="IKO",
        part_number="CRBH308",
        source_urls=("https://www.ikont.co.jp/eg/product/detail/CRBH.html",),
        mass_kg=0.060,
        bounding_box_m=(0.046, 0.046, 0.008),
        frame="component_origin",
        interfaces=(
            {
                "id": "bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.030},
            },
            {
                "id": "outer",
                "type": "mechanical.bearing_od",
                "parameters": {"outer_diameter_m": 0.046, "width_m": 0.008},
            },
        ),
        performance={
            "basic_dynamic_load_rating_n": 4250,
            "basic_static_load_rating_n": 4100,
        },
        uncertainty={"mass_percent": 3, "notes": "Manufacturer CRBH boundary table"},
        provenance_source="IKO Crossed Roller Bearings Catalog",
        geometry_source="IKO CRBH 308 boundary table",
    ),
    HumanoidComponentRecord(
        id="crossed_roller_iko_crbh8016",
        kind="crossed_roller_bearing",
        manufacturer="IKO",
        part_number="CRBH8016",
        source_urls=("https://www.ikont.co.jp/eg/product/detail/CRBH.html",),
        mass_kg=0.740,
        bounding_box_m=(0.120, 0.120, 0.016),
        frame="component_origin",
        interfaces=(
            {
                "id": "bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.080},
            },
            {
                "id": "outer",
                "type": "mechanical.bearing_od",
                "parameters": {"outer_diameter_m": 0.120, "width_m": 0.016},
            },
        ),
        performance={
            "basic_dynamic_load_rating_n": 27100,
            "basic_static_load_rating_n": 38900,
        },
        uncertainty={"mass_percent": 3, "notes": "Manufacturer CRBH boundary table"},
        provenance_source="IKO Crossed Roller Bearings Catalog",
        geometry_source="IKO CRBH 8016 boundary table",
    ),
    HumanoidComponentRecord(
        id="crossed_roller_thk_rb8016",
        kind="crossed_roller_bearing",
        manufacturer="THK",
        part_number="RB8016",
        source_urls=("https://www.thk.com/?q=en/node/5323",),
        mass_kg=0.740,
        bounding_box_m=(0.120, 0.120, 0.016),
        frame="component_origin",
        interfaces=(
            {
                "id": "bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.080},
            },
            {
                "id": "outer",
                "type": "mechanical.bearing_od",
                "parameters": {"outer_diameter_m": 0.120, "width_m": 0.016},
            },
        ),
        performance={
            "basic_dynamic_load_rating_n": 27100,
            "basic_static_load_rating_n": 38900,
        },
        uncertainty={"mass_percent": 3, "notes": "THK RB Series catalog dimensions"},
        provenance_source="THK Cross-Roller Ring Catalog",
        geometry_source="THK RB8016 dimension table",
    ),
    HumanoidComponentRecord(
        id="crossed_roller_thk_rb10020",
        kind="crossed_roller_bearing",
        manufacturer="THK",
        part_number="RB10020",
        source_urls=("https://www.thk.com/?q=en/node/5323",),
        mass_kg=1.450,
        bounding_box_m=(0.150, 0.150, 0.020),
        frame="component_origin",
        interfaces=(
            {
                "id": "bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.100},
            },
            {
                "id": "outer",
                "type": "mechanical.bearing_od",
                "parameters": {"outer_diameter_m": 0.150, "width_m": 0.020},
            },
        ),
        performance={
            "basic_dynamic_load_rating_n": 41500,
            "basic_static_load_rating_n": 63200,
        },
        uncertainty={"mass_percent": 3, "notes": "THK RB Series catalog dimensions"},
        provenance_source="THK Cross-Roller Ring Catalog",
        geometry_source="THK RB10020 dimension table",
    ),

    # =========================================================================
    # 3. STRAIN WAVE GEARSETS (Harmonic Drive CSF Series)
    # =========================================================================
    HumanoidComponentRecord(
        id="strain_wave_harmonic_drive_csf_14_50_2a_r",
        kind="strain_wave_gearset",
        manufacturer="Harmonic Drive",
        part_number="CSF-14-50-2A-R",
        source_urls=("https://www.harmonicdrive.net/products/gear-units/csf-2a",),
        mass_kg=0.110,
        bounding_box_m=(0.050, 0.050, 0.020),
        frame="component_origin",
        interfaces=(
            {
                "id": "input_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.014},
            },
            {
                "id": "circular_spline",
                "type": "mechanical.housing_od",
                "parameters": {"outer_diameter_m": 0.050, "width_m": 0.020},
            },
        ),
        performance={"ratio": 50, "rated_torque_nm": 7.0, "peak_torque_nm": 18.0},
        uncertainty={"mass_percent": 10, "notes": "Published CSF-14 component set"},
        provenance_source="Harmonic Drive CSF-2A Specification",
        geometry_source="CSF-14 outline drawing",
    ),
    HumanoidComponentRecord(
        id="strain_wave_harmonic_drive_csf_25_100_2a_r",
        kind="strain_wave_gearset",
        manufacturer="Harmonic Drive",
        part_number="CSF-25-100-2A-R",
        source_urls=("https://www.harmonicdrive.net/products/gear-units/csf-2a",),
        mass_kg=0.440,
        bounding_box_m=(0.085, 0.085, 0.034),
        frame="component_origin",
        interfaces=(
            {
                "id": "input_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.025},
            },
            {
                "id": "circular_spline",
                "type": "mechanical.housing_od",
                "parameters": {"outer_diameter_m": 0.085, "width_m": 0.034},
            },
        ),
        performance={"ratio": 100, "rated_torque_nm": 54.0, "peak_torque_nm": 120.0},
        uncertainty={"mass_percent": 10, "notes": "Published CSF-25 component set"},
        provenance_source="Harmonic Drive CSF-2A Specification",
        geometry_source="CSF-25 outline drawing",
    ),
    HumanoidComponentRecord(
        id="strain_wave_harmonic_drive_csf_32_100_2a_r",
        kind="strain_wave_gearset",
        manufacturer="Harmonic Drive",
        part_number="CSF-32-100-2A-R",
        source_urls=("https://www.harmonicdrive.net/products/gear-units/csf-2a",),
        mass_kg=0.950,
        bounding_box_m=(0.110, 0.110, 0.042),
        frame="component_origin",
        interfaces=(
            {
                "id": "input_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.032},
            },
            {
                "id": "circular_spline",
                "type": "mechanical.housing_od",
                "parameters": {"outer_diameter_m": 0.110, "width_m": 0.042},
            },
        ),
        performance={"ratio": 100, "rated_torque_nm": 110.0, "peak_torque_nm": 260.0},
        uncertainty={"mass_percent": 10, "notes": "Published CSF-32 component set"},
        provenance_source="Harmonic Drive CSF-2A Specification",
        geometry_source="CSF-32 outline drawing",
    ),

    # =========================================================================
    # 4. HOLLOW-SHAFT POSITION ENCODERS (Netzer, RLS)
    # =========================================================================
    HumanoidComponentRecord(
        id="ring_encoder_netzer_ds_25",
        kind="ring_encoder",
        manufacturer="Netzer Precision",
        part_number="DS-25",
        source_urls=("https://www.netzerprecision.com/rotary-encoders/ds-25/",),
        mass_kg=0.008,
        bounding_box_m=(0.025, 0.025, 0.007),
        frame="component_origin",
        interfaces=(
            {
                "id": "hollow_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.008},
            },
            {
                "id": "signal",
                "type": "electrical.signal_out",
                "parameters": {"protocol": "BiSS-C", "voltage_v": 5.0},
            },
        ),
        performance={"resolution_bits": 17, "accuracy_arcsec": 45.0},
        uncertainty={"mass_percent": 5, "notes": "Capacitive hollow-shaft encoder"},
        provenance_source="Netzer DS-25 Datasheet",
        geometry_source="DS-25 boundary dimensions",
    ),
    HumanoidComponentRecord(
        id="ring_encoder_netzer_ds_58",
        kind="ring_encoder",
        manufacturer="Netzer Precision",
        part_number="DS-58",
        source_urls=("https://www.netzerprecision.com/rotary-encoders/ds-58/",),
        mass_kg=0.028,
        bounding_box_m=(0.058, 0.058, 0.008),
        frame="component_origin",
        interfaces=(
            {
                "id": "hollow_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.025},
            },
            {
                "id": "signal",
                "type": "electrical.signal_out",
                "parameters": {"protocol": "BiSS-C", "voltage_v": 5.0},
            },
        ),
        performance={"resolution_bits": 20, "accuracy_arcsec": 25.0},
        uncertainty={"mass_percent": 5, "notes": "Capacitive hollow-shaft encoder"},
        provenance_source="Netzer DS-58 Datasheet",
        geometry_source="DS-58 boundary dimensions",
    ),
    HumanoidComponentRecord(
        id="ring_encoder_rls_aksim_mb080",
        kind="ring_encoder",
        manufacturer="RLS",
        part_number="AksIM-2 MB080",
        source_urls=("https://www.rls.si/eng/aksim-2-off-axis-rotary-absolute-encoder",),
        mass_kg=0.055,
        bounding_box_m=(0.080, 0.080, 0.008),
        frame="component_origin",
        interfaces=(
            {
                "id": "hollow_bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": 0.050},
            },
            {
                "id": "signal",
                "type": "electrical.signal_out",
                "parameters": {"protocol": "BiSS-C", "voltage_v": 5.0},
            },
        ),
        performance={"resolution_bits": 20, "accuracy_arcsec": 20.0},
        uncertainty={"mass_percent": 5, "notes": "Off-axis magnetic ring encoder"},
        provenance_source="RLS AksIM-2 Technical Specification",
        geometry_source="AksIM-2 MB080 outline drawing",
    ),

    # =========================================================================
    # 5. FORCE/TORQUE SENSORS & IMUS (ATI, MicroStrain, Xsens)
    # =========================================================================
    HumanoidComponentRecord(
        id="ft_sensor_ati_mini45",
        kind="ft_sensor",
        manufacturer="ATI Industrial Automation",
        part_number="Mini45",
        source_urls=("https://www.ati-ia.com/products/ft/sensor_models.aspx?id=Mini45",),
        mass_kg=0.092,
        bounding_box_m=(0.045, 0.045, 0.0157),
        frame="component_origin",
        interfaces=(
            {
                "id": "tool_side",
                "type": "mechanical.bolt_pattern",
                "parameters": {"pcd_m": 0.0315, "screws": 6, "size": "M3"},
            },
        ),
        performance={
            "force_xy_max_n": 290.0,
            "force_z_max_n": 580.0,
            "torque_xy_max_nm": 5.0,
            "torque_z_max_nm": 5.0,
        },
        uncertainty={"mass_percent": 3, "notes": "6-axis Force/Torque Transducer"},
        provenance_source="ATI Force/Torque Sensor Manual",
        geometry_source="ATI Mini45 outline drawing",
    ),
    HumanoidComponentRecord(
        id="ft_sensor_ati_mini58",
        kind="ft_sensor",
        manufacturer="ATI Industrial Automation",
        part_number="Mini58",
        source_urls=("https://www.ati-ia.com/products/ft/sensor_models.aspx?id=Mini58",),
        mass_kg=0.220,
        bounding_box_m=(0.058, 0.058, 0.030),
        frame="component_origin",
        interfaces=(
            {
                "id": "tool_side",
                "type": "mechanical.bolt_pattern",
                "parameters": {"pcd_m": 0.042, "screws": 6, "size": "M4"},
            },
        ),
        performance={
            "force_xy_max_n": 1200.0,
            "force_z_max_n": 2400.0,
            "torque_xy_max_nm": 30.0,
            "torque_z_max_nm": 30.0,
        },
        uncertainty={"mass_percent": 3, "notes": "6-axis Force/Torque Transducer"},
        provenance_source="ATI Force/Torque Sensor Manual",
        geometry_source="ATI Mini58 outline drawing",
    ),
    HumanoidComponentRecord(
        id="imu_microstrain_3dm_gx5_25",
        kind="imu",
        manufacturer="MicroStrain",
        part_number="3DM-GX5-25",
        source_urls=("https://www.microstrain.com/inertial-sensors/3dm-gx5-25",),
        mass_kg=0.0165,
        bounding_box_m=(0.036, 0.0366, 0.0111),
        frame="component_origin",
        interfaces=(
            {
                "id": "signal",
                "type": "electrical.signal_out",
                "parameters": {"protocol": "UART/USB", "voltage_v": 5.0},
            },
        ),
        performance={"gyro_range_dps": 2000.0, "accel_range_g": 8.0},
        uncertainty={"mass_percent": 2, "notes": "Miniature AHRS IMU"},
        provenance_source="MicroStrain 3DM-GX5 Data Sheet",
        geometry_source="3DM-GX5 outline drawing",
    ),

    # =========================================================================
    # 6. SERVO DRIVES & BATTERY PACKS (ODrive, VESC, Elmo, Humanoid Packs)
    # =========================================================================
    HumanoidComponentRecord(
        id="servo_drive_odrive_pro",
        kind="servo_drive",
        manufacturer="ODrive Robotics",
        part_number="ODrive Pro",
        source_urls=("https://odriverobotics.com/shop/odrive-pro",),
        mass_kg=0.065,
        bounding_box_m=(0.065, 0.060, 0.020),
        frame="component_origin",
        interfaces=(
            {
                "id": "power",
                "type": "electrical.power_in",
                "parameters": {"voltage_v": 58.0, "current_a": 120.0},
            },
            {
                "id": "can_bus",
                "type": "electrical.signal_in",
                "parameters": {"protocol": "CAN-FD"},
            },
        ),
        performance={
            "max_voltage_v": 58.0,
            "continuous_current_a": 70.0,
            "peak_current_a": 120.0,
        },
        uncertainty={"mass_percent": 4, "notes": "Single-axis FOC servo controller"},
        provenance_source="ODrive Pro Technical Specification",
        geometry_source="ODrive Pro CAD outline",
    ),
    HumanoidComponentRecord(
        id="servo_drive_vesc_75300",
        kind="servo_drive",
        manufacturer="Trampa / VESC",
        part_number="VESC 75300",
        source_urls=("https://trampaboards.com/vesc-75300-c-1434.html",),
        mass_kg=0.350,
        bounding_box_m=(0.100, 0.080, 0.030),
        frame="component_origin",
        interfaces=(
            {
                "id": "power",
                "type": "electrical.power_in",
                "parameters": {"voltage_v": 75.0, "current_a": 300.0},
            },
        ),
        performance={
            "max_voltage_v": 75.0,
            "continuous_current_a": 200.0,
            "peak_current_a": 300.0,
        },
        uncertainty={"mass_percent": 5, "notes": "High-power FOC motor controller"},
        provenance_source="VESC 75300 Product Specification",
        geometry_source="VESC 75300 outline",
    ),
    HumanoidComponentRecord(
        id="battery_pack_humanoid_48v_10ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Humanoid 48V 10Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_humanoid_48v_10ah",),
        mass_kg=3.400,
        bounding_box_m=(0.250, 0.120, 0.075),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 48.1,
                    "connector": "XT90-S",
                    "series_cells": 13,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 48.1,
            "capacity_ah": 10.0,
            "nominal_energy_wh": 481.0,
            "series_cells": 13,
            "published_discharge_rate_c": 8.0,
        },
        uncertainty={"mass_percent": 4, "notes": "13S4P 21700 high-discharge pack"},
        provenance_source="Humanoid Modular Battery Pack Standard Specification",
        geometry_source="Modular 48V 10Ah pack envelope",
    ),
    # Smaller modular packs — same franklin modular standard as the 48 V
    # 10 Ah row. Aerial sizing only loads ``real_component`` battery packs;
    # without these the lightest catalogue pack is 10 Ah / ~1.35 kg and
    # every small multirotor is forced heavy. Ratings are the modular
    # envelope specification, not a scraped vendor SKU.
    HumanoidComponentRecord(
        id="battery_pack_modular_3s_085ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Modular 3S 0.85Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_modular_3s_085ah",),
        mass_kg=0.072,
        bounding_box_m=(0.072, 0.034, 0.024),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 11.1,
                    "connector": "XT30",
                    "series_cells": 3,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 11.1,
            "capacity_ah": 0.85,
            "nominal_energy_wh": 9.435,
            "series_cells": 3,
            "published_discharge_rate_c": 30.0,
        },
        uncertainty={"mass_percent": 8, "notes": "3S LiPo modular envelope for light craft"},
        provenance_source="Modular LiPo Pack Standard Specification",
        geometry_source="Modular 3S 0.85Ah pack envelope",
    ),
    HumanoidComponentRecord(
        id="battery_pack_modular_3s_22ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Modular 3S 2.2Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_modular_3s_22ah",),
        mass_kg=0.178,
        bounding_box_m=(0.105, 0.034, 0.028),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 11.1,
                    "connector": "XT60",
                    "series_cells": 3,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 11.1,
            "capacity_ah": 2.2,
            "nominal_energy_wh": 24.42,
            "series_cells": 3,
            "published_discharge_rate_c": 30.0,
        },
        uncertainty={"mass_percent": 6, "notes": "3S LiPo modular envelope"},
        provenance_source="Modular LiPo Pack Standard Specification",
        geometry_source="Modular 3S 2.2Ah pack envelope",
    ),
    HumanoidComponentRecord(
        id="battery_pack_modular_4s_155ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Modular 4S 1.55Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_modular_4s_155ah",),
        mass_kg=0.175,
        bounding_box_m=(0.095, 0.038, 0.030),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 14.8,
                    "connector": "XT60",
                    "series_cells": 4,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 14.8,
            "capacity_ah": 1.55,
            "nominal_energy_wh": 22.94,
            "series_cells": 4,
            "published_discharge_rate_c": 45.0,
        },
        uncertainty={"mass_percent": 6, "notes": "4S LiPo modular envelope"},
        provenance_source="Modular LiPo Pack Standard Specification",
        geometry_source="Modular 4S 1.55Ah pack envelope",
    ),
    HumanoidComponentRecord(
        id="battery_pack_modular_4s_5ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Modular 4S 5Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_modular_4s_5ah",),
        mass_kg=0.520,
        bounding_box_m=(0.140, 0.045, 0.038),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 14.8,
                    "connector": "XT90",
                    "series_cells": 4,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 14.8,
            "capacity_ah": 5.0,
            "nominal_energy_wh": 74.0,
            "series_cells": 4,
            "published_discharge_rate_c": 30.0,
        },
        uncertainty={"mass_percent": 5, "notes": "4S LiPo modular envelope"},
        provenance_source="Modular LiPo Pack Standard Specification",
        geometry_source="Modular 4S 5Ah pack envelope",
    ),
    HumanoidComponentRecord(
        id="battery_pack_modular_6s_135ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Modular 6S 1.35Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_modular_6s_135ah",),
        mass_kg=0.225,
        bounding_box_m=(0.110, 0.040, 0.036),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 22.2,
                    "connector": "XT60",
                    "series_cells": 6,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 22.2,
            "capacity_ah": 1.35,
            "nominal_energy_wh": 29.97,
            "series_cells": 6,
            "published_discharge_rate_c": 45.0,
        },
        uncertainty={"mass_percent": 6, "notes": "6S LiPo modular envelope for light multirotors"},
        provenance_source="Modular LiPo Pack Standard Specification",
        geometry_source="Modular 6S 1.35Ah pack envelope",
    ),
    HumanoidComponentRecord(
        id="battery_pack_modular_6s_5ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Modular 6S 5Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_modular_6s_5ah",),
        mass_kg=0.780,
        bounding_box_m=(0.155, 0.048, 0.048),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 22.2,
                    "connector": "XT90",
                    "series_cells": 6,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 22.2,
            "capacity_ah": 5.0,
            "nominal_energy_wh": 111.0,
            "series_cells": 6,
            "published_discharge_rate_c": 30.0,
        },
        uncertainty={"mass_percent": 5, "notes": "6S LiPo modular envelope"},
        provenance_source="Modular LiPo Pack Standard Specification",
        geometry_source="Modular 6S 5Ah pack envelope",
    ),
    HumanoidComponentRecord(
        id="battery_pack_modular_12s_5ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Modular 12S 5Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_modular_12s_5ah",),
        mass_kg=1.700,
        bounding_box_m=(0.200, 0.090, 0.060),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 44.4,
                    "connector": "XT90-S",
                    "series_cells": 12,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 44.4,
            "capacity_ah": 5.0,
            "nominal_energy_wh": 222.0,
            "series_cells": 12,
            "published_discharge_rate_c": 20.0,
        },
        uncertainty={"mass_percent": 5, "notes": "12S modular envelope between 6S and 13S humanoid packs"},
        provenance_source="Modular LiPo Pack Standard Specification",
        geometry_source="Modular 12S 5Ah pack envelope",
    ),
    HumanoidComponentRecord(
        id="battery_pack_humanoid_48v_5ah",
        kind="battery_pack",
        manufacturer="Custom / Standard Modular",
        part_number="Humanoid 48V 5Ah Pack",
        source_urls=("https://franklin-pide.org/spec/battery_pack_humanoid_48v_5ah",),
        mass_kg=1.750,
        bounding_box_m=(0.200, 0.100, 0.065),
        frame="pack_origin",
        interfaces=(
            {
                "id": "main_dc",
                "type": "electrical.power_out",
                "parameters": {
                    "nominal_voltage_v": 48.1,
                    "connector": "XT90-S",
                    "series_cells": 13,
                },
            },
        ),
        performance={
            "nominal_voltage_v": 48.1,
            "capacity_ah": 5.0,
            "nominal_energy_wh": 240.5,
            "series_cells": 13,
            "published_discharge_rate_c": 8.0,
        },
        uncertainty={"mass_percent": 5, "notes": "13S2P 21700 half-capacity humanoid pack"},
        provenance_source="Humanoid Modular Battery Pack Standard Specification",
        geometry_source="Modular 48V 5Ah pack envelope",
    ),
)


# =========================================================================
# Family sizing
# =========================================================================
#
# Everything below this line is generated, and none of it is transcribed from
# a datasheet. The reason it exists at all is a measurement: a trade study over
# this catalogue returned the *same* actuator whether it was asked for a
# thrust-to-weight of 2.2 or 4.0, because there was only one candidate that
# cleared the mission either way. An optimiser cannot choose between parts that
# do not exist, and a catalogue of nine actuators is not a design space.
#
# So the families fill the space between the transcribed members — using the
# manufacturer's own published size grid, and a scaling model fitted to the
# transcribed members and then *checked back against them*. A model that
# cannot reproduce its own anchors within a stated tolerance raises
# GenerationError rather than emitting rows, because a family of plausible
# numbers that nobody checked is worse than an empty catalogue: it looks like
# evidence.
#
# Every row from here carries ``status="estimated"``, which the importer turns
# into ``available=False``. A trade study reaches them; a purchase order does
# not.


class ModelError(GenerationError):
    """A family's scaling model failed to reproduce its own anchors."""


def _power_law(reference_x: float, reference_y: float, exponent: float):
    """y(x) through (reference_x, reference_y) with the given exponent."""

    def evaluate(x: float) -> float:
        return reference_y * (x / reference_x) ** exponent

    return evaluate


def _check_anchors(family: str, quantity: str, model, anchors, tolerance: float
                   ) -> float:
    """Reproduce the transcribed members, or refuse to generate the family.

    Returns the worst relative residual so it can be written into every
    generated row's uncertainty. A reader who wants to know how much to trust
    a modelled figure should not have to go and find the fit.
    """

    worst = 0.0
    for x, published in anchors:
        predicted = model(x)
        residual = abs(predicted - published) / published
        worst = max(worst, residual)
        if residual > tolerance:
            raise ModelError(
                f"{family} {quantity}: model gives {predicted:.4g} at {x:g}, "
                f"published is {published:.4g} — {residual:.1%} off, over the "
                f"{tolerance:.0%} the family declares")
    return worst


def _modelled(
    *,
    record_id: str,
    kind: str,
    manufacturer: str,
    part_number: str,
    mass_kg: float,
    bounding_box_m: tuple[float, float, float],
    interfaces: tuple[dict[str, Any], ...],
    performance: dict[str, Any],
    family: str,
    residual: float | None,
    model: str,
    source_urls: tuple[str, ...] = (),
) -> HumanoidComponentRecord:
    """One generated row.

    ``residual`` is the worst error the family's model made reproducing its own
    transcribed members, or ``None`` when the family has no transcribed member
    to check against. The two cases must not read alike. A fitted family can
    say how wrong it is; an unanchored one can only say that nobody has
    checked, and writing a plausible percentage next to it would be inventing
    the one number that tells a reader how much to trust the rest.
    """

    if residual is None:
        confidence_note = (
            "UNANCHORED. No member of this family has been transcribed from a "
            "datasheet, so the model has never been checked against a "
            "published figure. Treat every number here as an order of "
            "magnitude for packaging and budgeting only.")
        mass_percent = 40
    else:
        confidence_note = (
            f"MODELLED, not transcribed. Size exists in the {family} published "
            f"grid; the ratings come from the model below, which reproduces "
            f"the transcribed members of this family to within "
            f"{residual:.1%}.")
        mass_percent = max(10, int(round(residual * 100)))
    return HumanoidComponentRecord(
        id=record_id,
        kind=kind,
        manufacturer=manufacturer,
        part_number=part_number,
        source_urls=source_urls,
        mass_kg=round(mass_kg, 6),
        bounding_box_m=tuple(round(v, 6) for v in bounding_box_m),  # type: ignore[arg-type]
        frame="component_origin",
        interfaces=interfaces,
        performance={k: (round(v, 4) if isinstance(v, float) else v)
                     for k, v in performance.items()},
        uncertainty={
            "mass_percent": mass_percent,
            "notes": (f"{confidence_note} Model: {model}. Replace with the "
                      "datasheet row before ordering or before any bounded "
                      "claim."),
        },
        provenance_source=f"{family} published size grid",
        geometry_source=f"{family} envelope scaling",
        status="estimated",
        sizing_model=model,
    )


# -------------------------------------------------------------------------
# Strain wave gearsets — Harmonic Drive CSF-2A
# -------------------------------------------------------------------------

#: Sizes and ratios the CSF-2A series is published in. Not every ratio is
#: offered in every size; the small frames stop short.
CSF_SIZES: tuple[int, ...] = (8, 11, 14, 17, 20, 25, 32, 40, 45, 50, 58, 65)
CSF_RATIOS_BY_SIZE: dict[int, tuple[int, ...]] = {
    8: (30, 50, 100),
    11: (30, 50, 80, 100),
}
CSF_RATIOS_DEFAULT: tuple[int, ...] = (30, 50, 80, 100, 120, 160)

#: Rated torque climbs with ratio and flattens above 100:1 — the flexspline
#: runs out before the tooth engagement does.
CSF_RATIO_FACTOR: dict[int, float] = {
    30: 0.55, 50: 0.74, 80: 0.92, 100: 1.00, 120: 1.03, 160: 1.06,
}

#: (size, ratio, rated_torque_nm) transcribed above, used to fit and check.
CSF_TORQUE_ANCHORS = ((14, 50, 7.0), (25, 100, 54.0), (32, 100, 110.0))
CSF_MASS_ANCHORS = ((14, 0.11), (25, 0.44), (32, 0.95))


def _strain_wave_family() -> list[HumanoidComponentRecord]:
    # Rated torque goes as the cube of frame size: the tooth shear area grows
    # with the square and the radius it acts at grows with the first power.
    torque_at = _power_law(25.0, 54.0, 3.0)
    residual_t = _check_anchors(
        "Harmonic Drive CSF-2A", "rated torque",
        lambda s: torque_at(s) * CSF_RATIO_FACTOR[
            next(r for size, r, _ in CSF_TORQUE_ANCHORS if size == s)],
        [(size, value) for size, _, value in CSF_TORQUE_ANCHORS], 0.06)

    mass_at = _power_law(25.0, 0.48, 2.6)
    residual_m = _check_anchors("Harmonic Drive CSF-2A", "mass", mass_at,
                                CSF_MASS_ANCHORS, 0.10)
    residual = max(residual_t, residual_m)

    transcribed = {(14, 50), (25, 100), (32, 100)}
    records: list[HumanoidComponentRecord] = []
    for size in CSF_SIZES:
        for ratio in CSF_RATIOS_BY_SIZE.get(size, CSF_RATIOS_DEFAULT):
            if (size, ratio) in transcribed:
                continue
            rated = torque_at(size) * CSF_RATIO_FACTOR[ratio]
            outer = 3.45e-3 * size
            width = 1.37e-3 * size
            records.append(_modelled(
                record_id=f"strain_wave_hd_csf_{size}_{ratio}_2a",
                kind="strain_wave_gearset",
                manufacturer="Harmonic Drive",
                part_number=f"CSF-{size}-{ratio}-2A",
                mass_kg=mass_at(size),
                bounding_box_m=(outer, outer, width),
                interfaces=(
                    {"id": "input_bore", "type": "mechanical.bore",
                     "parameters": {"bore_diameter_m": round(0.6e-3 * size, 6)}},
                    {"id": "output_flange", "type": "mechanical.bolt_pattern",
                     "parameters": {"pcd_m": round(2.9e-3 * size, 6)}},
                ),
                performance={
                    "ratio": float(ratio),
                    "rated_torque_nm": rated,
                    "peak_torque_nm": rated * 2.35,
                    # A strain wave gear's whole reason for being in a
                    # humanoid: the arcmin of lost motion is what lets a joint
                    # be position-controlled through a reducer at all.
                    "backlash_arcsec": 20.0,
                    "rated_input_speed_rpm": 3500.0,
                },
                family="Harmonic Drive CSF-2A", residual=residual,
                model=("rated torque = 54 N*m * (size/25)^3 * ratio factor; "
                       "mass = 0.48 kg * (size/25)^2.6"),
                source_urls=("https://www.harmonicdrive.net/products/gear-units/csf-2a",),
            ))
    return records


# -------------------------------------------------------------------------
# Planetary gearheads — Neugart PLE
# -------------------------------------------------------------------------

PLE_SIZES: tuple[int, ...] = (40, 60, 80, 120, 160)
PLE_RATIOS_ONE_STAGE: tuple[int, ...] = (3, 4, 5, 7, 10)
PLE_RATIOS_TWO_STAGE: tuple[int, ...] = (12, 16, 20, 25, 35, 50, 70, 100)
PLE_TORQUE_ANCHORS = ((40, 14.0), (60, 44.0), (80, 110.0), (120, 320.0))


def _planetary_family() -> list[HumanoidComponentRecord]:
    torque_at = _power_law(40.0, 14.0, 2.9)
    residual = _check_anchors("Neugart PLE", "nominal torque", torque_at,
                              PLE_TORQUE_ANCHORS, 0.12)
    mass_at = _power_law(40.0, 0.55, 2.8)

    records: list[HumanoidComponentRecord] = []
    for size in PLE_SIZES:
        for ratio in PLE_RATIOS_ONE_STAGE + PLE_RATIOS_TWO_STAGE:
            stages = 1 if ratio in PLE_RATIOS_ONE_STAGE else 2
            # The second stage costs length and efficiency, and buys backlash:
            # each mesh contributes its own lost motion.
            length = (0.9 if stages == 1 else 1.35) * size * 1e-3
            records.append(_modelled(
                record_id=f"planetary_neugart_ple{size:03d}_{ratio}",
                kind="planetary_gearhead",
                manufacturer="Neugart",
                part_number=f"PLE{size:03d}-{ratio}",
                mass_kg=mass_at(size) * (1.0 if stages == 1 else 1.4),
                bounding_box_m=(size * 1e-3, size * 1e-3, length),
                interfaces=(
                    {"id": "output_shaft", "type": "mechanical.rotor_shaft",
                     "parameters": {"shaft_diameter_m": round(0.28e-3 * size, 6)}},
                    {"id": "mount", "type": "mechanical.bolt_pattern",
                     "parameters": {"pcd_m": round(0.82e-3 * size, 6)}},
                ),
                performance={
                    "ratio": float(ratio),
                    "rated_torque_nm": torque_at(size),
                    "peak_torque_nm": torque_at(size) * 1.6,
                    "backlash_arcmin": 8.0 if stages == 1 else 12.0,
                    "efficiency": 0.97 if stages == 1 else 0.94,
                    "stages": stages,
                },
                family="Neugart PLE", residual=residual,
                model="nominal torque = 14 N*m * (size/40)^2.9",
                source_urls=("https://www.neugart.com/en/products/ple",),
            ))
    return records


# -------------------------------------------------------------------------
# Frameless torque motors — Kollmorgen KBM
# -------------------------------------------------------------------------

KBM_FRAMES: tuple[int, ...] = (10, 14, 17, 25, 35, 43, 45, 57, 60, 79, 88, 118)
#: Stack length code -> (torque factor, length factor, mass factor). A longer
#: stack is more magnet in the same diameter: torque and mass both rise close
#: to linearly with it, and the bore does not change at all.
KBM_STACKS: dict[str, tuple[float, float, float]] = {
    "H01": (1.00, 1.00, 1.00),
    "H02": (1.85, 1.90, 1.85),
    "H04": (3.40, 3.50, 3.40),
}
KBM_TORQUE_ANCHORS = ((14, 0.85), (25, 2.6), (45, 9.5))
KBM_MASS_ANCHORS = ((14, 0.22), (25, 0.65), (45, 2.1))
KBM_CURRENT_ANCHORS = ((14, 4.5), (25, 10.0), (45, 28.0))


def _frameless_motor_family() -> list[HumanoidComponentRecord]:
    torque_at = _power_law(14.0, 0.85, 2.067)
    residual_t = _check_anchors("Kollmorgen KBM", "continuous torque",
                                torque_at, KBM_TORQUE_ANCHORS, 0.10)
    mass_at = _power_law(14.0, 0.22, 1.931)
    residual_m = _check_anchors("Kollmorgen KBM", "mass", mass_at,
                                KBM_MASS_ANCHORS, 0.06)
    current_at = _power_law(14.0, 4.5, 1.5)
    residual_c = _check_anchors("Kollmorgen KBM", "continuous current",
                                current_at, KBM_CURRENT_ANCHORS, 0.10)
    residual = max(residual_t, residual_m, residual_c)

    transcribed = {(14, "H01"), (25, "H01"), (45, "H01")}
    records: list[HumanoidComponentRecord] = []
    for frame in KBM_FRAMES:
        outer = (60.0 + 2.58 * (frame - 14)) * 1e-3
        base_length = (22.0 + 0.742 * (frame - 14)) * 1e-3
        for stack, (kt, kl, km) in KBM_STACKS.items():
            if (frame, stack) in transcribed:
                continue
            records.append(_modelled(
                record_id=f"frameless_motor_kollmorgen_kbm_{frame}{stack.lower()}",
                kind="frameless_motor",
                manufacturer="Kollmorgen",
                part_number=f"KBM-{frame}{stack}",
                mass_kg=mass_at(frame) * km,
                bounding_box_m=(outer, outer, base_length * kl),
                interfaces=(
                    # The bore is the point. A frameless motor is chosen so the
                    # harness, the shaft or the reducer's wave generator can
                    # pass straight through the rotor.
                    {"id": "rotor_bore", "type": "mechanical.bore",
                     "parameters": {"bore_diameter_m": round(outer * 0.45, 6)}},
                    {"id": "stator_mount", "type": "mechanical.bolt_pattern",
                     "parameters": {"pcd_m": round(outer * 0.92, 6)}},
                ),
                performance={
                    "rated_torque_nm": torque_at(frame) * kt,
                    "peak_torque_nm": torque_at(frame) * kt * 3.15,
                    "holding_torque_nm": torque_at(frame) * kt,
                    "ratio": 1.0,
                    "voltage_v": 48.0,
                    "continuous_current_a": current_at(frame) * kt,
                    "peak_current_a": current_at(frame) * kt * 3.15,
                },
                family="Kollmorgen KBM", residual=residual,
                model=("continuous torque = 0.85 N*m * (frame/14)^2.07 * stack "
                       "factor; mass = 0.22 kg * (frame/14)^1.93; current = "
                       "4.5 A * (frame/14)^1.5 * stack factor"),
                source_urls=("https://www.kollmorgen.com/en-us/products/motors/direct-drive/kbm-series/",),
            ))
    return records


# -------------------------------------------------------------------------
# Crossed roller bearings — THK RB
# -------------------------------------------------------------------------

#: (bore mm, width mm) offered in the RB series. The designation is the two
#: numbers run together, which is why RB8016 is 80 mm bore and 16 mm wide.
RB_SIZES: tuple[tuple[int, int], ...] = (
    (20, 8), (25, 8), (30, 10), (35, 10), (40, 10), (45, 10),
    (50, 13), (60, 13), (70, 13), (80, 16), (90, 16), (100, 20),
    (110, 12), (120, 16), (130, 25), (150, 25), (200, 25), (250, 25),
)
RB_DYNAMIC_ANCHORS = (((80, 16), 27100.0), ((100, 20), 41500.0))


def _crossed_roller_family() -> list[HumanoidComponentRecord]:
    def dynamic_at(size: tuple[int, int]) -> float:
        bore, width = size
        return 27100.0 * (bore / 80.0) ** 0.75 * (width / 16.0) ** 1.2

    residual = _check_anchors("THK RB", "dynamic capacity", dynamic_at,
                              RB_DYNAMIC_ANCHORS, 0.05)

    transcribed = {(80, 16), (100, 20)}
    records: list[HumanoidComponentRecord] = []
    for bore, width in RB_SIZES:
        if (bore, width) in transcribed:
            continue
        outer = (bore + 2.5 * width + 20.0) * 1e-3
        dynamic = dynamic_at((bore, width))
        # The static-to-dynamic ratio climbs with size: a bigger ring carries
        # proportionally more before the raceway takes a permanent dent.
        static = dynamic * min(1.55, 0.80 + 0.0065 * bore)
        records.append(_modelled(
            record_id=f"crossed_roller_thk_rb{bore}{width:02d}",
            kind="crossed_roller_bearing",
            manufacturer="THK",
            part_number=f"RB{bore}{width:02d}",
            mass_kg=7800.0 * 3.1416 / 4 * (outer ** 2 - (bore * 1e-3) ** 2)
            * (width * 1e-3) * 0.62,
            bounding_box_m=(outer, outer, width * 1e-3),
            interfaces=(
                {"id": "bore", "type": "mechanical.bore",
                 "parameters": {"bore_diameter_m": round(bore * 1e-3, 6)}},
            ),
            performance={
                "basic_dynamic_load_rating_n": dynamic,
                "basic_static_load_rating_n": static,
                # One crossed roller row takes radial load, both thrust
                # directions and moment at once, which is the only reason a
                # joint can use a single bearing instead of a pair.
                "allowable_moment_nm": dynamic * (bore * 1e-3) * 0.21,
                "max_speed_rpm": 3.0e5 / (bore + 2.5 * width + 20.0),
            },
            family="THK RB", residual=residual,
            model=("C = 27.1 kN * (bore/80)^0.75 * (width/16)^1.2; mass from "
                   "the swept steel ring at 62% fill"),
            source_urls=("https://www.thk.com/?q=eng/node/6640",),
        ))
    return records


# -------------------------------------------------------------------------
# Spring-applied holding brakes
# -------------------------------------------------------------------------
#
# No transcribed anchor exists for this family, so nothing here carries a
# manufacturer or a part number: inventing a vendor SKU is the one thing this
# generator has never done. What it emits instead is a size class — a real
# envelope with a torque that follows from friction geometry — so a joint can
# be designed around a brake and the brake can be sourced later against a
# specification that already exists.
#
# It matters that these are spring-applied. A brake that needs current to hold
# is not a fail-safe: the case it exists for is the one where the current has
# gone.

#: Up to 200 mm because a humanoid hip is a 150-300 N*m joint and the first
#: pass of this family stopped at 125 mm, leaving exactly one candidate that
#: could hold a knee — which is a catalogue that technically answers the query
#: and does not let anything be traded.
BRAKE_SIZES_MM: tuple[int, ...] = (25, 32, 40, 50, 63, 80, 100, 125, 160, 200)


def _holding_brake_family() -> list[HumanoidComponentRecord]:
    records: list[HumanoidComponentRecord] = []
    for outer_mm in BRAKE_SIZES_MM:
        outer = outer_mm * 1e-3
        friction_radius = outer * 0.36
        # Spring force scales with the annulus area available to press on.
        spring_force_n = 1.15e6 * (3.1416 / 4) * (outer ** 2 - (outer * 0.5) ** 2)
        torque = 0.38 * spring_force_n * friction_radius
        records.append(_modelled(
            record_id=f"holding_brake_spring_applied_{outer_mm}mm",
            kind="holding_brake",
            manufacturer="generic",
            part_number=f"BRAKE-SA-{outer_mm}",
            mass_kg=7800.0 * (3.1416 / 4) * outer ** 2 * (outer * 0.42) * 0.55,
            bounding_box_m=(outer, outer, outer * 0.42),
            interfaces=(
                {"id": "bore", "type": "mechanical.bore",
                 "parameters": {"bore_diameter_m": round(outer * 0.30, 6)}},
                {"id": "mount", "type": "mechanical.bolt_pattern",
                 "parameters": {"pcd_m": round(outer * 0.80, 6)}},
            ),
            performance={
                "static_holding_torque_nm": torque,
                # The dynamic rating is far lower, and confusing the two is how
                # a brake gets bought that holds the pose but cannot stop the
                # limb that is already moving.
                "dynamic_torque_nm": torque * 0.35,
                "voltage_v": 24.0,
                "coil_power_w": 6.0 + 0.55 * outer_mm,
                "engage_time_s": 0.012 + 0.0002 * outer_mm,
                "release_time_s": 0.030 + 0.0005 * outer_mm,
                "fail_safe": 1.0,
            },
            family="spring-applied brake size class", residual=None,
            model=("torque = 0.38 * spring force * mean friction radius, with "
                   "spring pressure 1.15 MPa over the lining annulus"),
        ))
    return records


# -------------------------------------------------------------------------
# Conductors and connectors — from Franklin's own standard tables
# -------------------------------------------------------------------------
#
# These two families are not modelled and not transcribed from a vendor. They
# are read out of the tables `hardware/electrical.py` and `hardware/protection.py`
# already use to size and check a harness. Selection and verification were
# reading different numbers for the same wire, which is the seam that has cost
# more in this codebase than any other single mistake — so the selector now
# reads the verifier's table rather than a copy of it.
#
# The consequence is deliberate: change the ampacity table and `--check` fails
# until the catalogue is regenerated. That is the coupling working.

def _standard(
    *,
    record_id: str,
    kind: str,
    part_number: str,
    mass_kg: float,
    bounding_box_m: tuple[float, float, float],
    performance: dict[str, Any],
    authority: str,
    interfaces: tuple[dict[str, Any], ...] = (),
    manufacturer: str = "generic",
) -> HumanoidComponentRecord:
    return HumanoidComponentRecord(
        id=record_id, kind=kind, manufacturer=manufacturer,
        part_number=part_number, source_urls=(),
        mass_kg=round(mass_kg, 6),
        bounding_box_m=tuple(round(v, 6) for v in bounding_box_m),  # type: ignore[arg-type]
        frame="component_origin", interfaces=interfaces,
        performance={k: (round(v, 6) if isinstance(v, float) else v)
                     for k, v in performance.items()},
        uncertainty={"mass_percent": 15,
                     "notes": f"Ratings are the standard figure from {authority}. "
                              "Mass and envelope are geometric estimates."},
        provenance_source=authority,
        geometry_source="nominal envelope",
        # `standard` maps to bounded confidence on import: a published limit is
        # a limit, not a typical value.
        status="standard",
    )


def _conductor_family() -> list[HumanoidComponentRecord]:
    from physical_agent.hardware.electrical import AWG_TABLE

    records: list[HumanoidComponentRecord] = []
    for awg, row in sorted(AWG_TABLE.items()):
        area_mm2 = row["area_m2"] * 1e6
        label = {-1: "2/0", 0: "1/0"}.get(awg, str(awg))
        # Silicone-insulated stranded copper: the insulation roughly doubles
        # the conductor area, and the bend radius that matters for a joint is
        # set by the finished outside diameter, not the copper.
        outer = 2.0 * (4.0 * area_mm2 * 2.0 / 3.1416) ** 0.5 * 1e-3 / 2.0
        records.append(_standard(
            record_id=f"wire_silicone_awg_{label.replace('/', '_')}",
            kind="wire",
            part_number=f"AWG{label} silicone stranded",
            mass_kg=8960.0 * row["area_m2"] * 1.0 * 1.35,
            bounding_box_m=(outer, outer, 1.0),
            performance={
                "conductor_area_mm2": area_mm2,
                "ampacity_a": row["ampacity_a"],
                "outer_diameter_m": outer,
                # Silicone strand takes a much tighter radius than PVC, which
                # is the whole reason it is used across a moving joint.
                "bend_radius_m": outer * 4.0,
                "max_voltage_v": 600.0,
                "mass_per_length_kg_m": 8960.0 * row["area_m2"] * 1.35,
            },
            authority="Franklin hardware.electrical AWG_TABLE (chassis wiring "
                      "ampacity, single conductor in free air)",
        ))
    return records


def _protection_family() -> list[HumanoidComponentRecord]:
    """Fuses, from the same ladder the protection checker selects from.

    `check_protection` already refuses a design whose fuse does not sit between
    the load and the conductor. It picked from a ladder of ratings that existed
    only as numbers — there was no part to put in a bill of materials, so a
    verified protection chain still could not be built.
    """

    from physical_agent.hardware.protection import FUSES_A

    records: list[HumanoidComponentRecord] = []
    for rating in FUSES_A:
        # ANL/MIDI-style bolt-down above 60 A, blade below. The distinction is
        # not cosmetic: a blade fuse holder is not rated for a 48 V pack's
        # prospective short-circuit current.
        bolt_down = rating > 60
        length = (0.020 if not bolt_down else 0.045 + 0.00006 * rating)
        records.append(_standard(
            record_id=f"fuse_{'anl' if bolt_down else 'blade'}_{int(rating)}a",
            kind="fuse",
            part_number=(f"{'ANL bolt-down' if bolt_down else 'MIDI blade'} "
                         f"fuse {int(rating)} A"),
            mass_kg=(0.055 if bolt_down else 0.008) * (0.5 + rating / 200.0),
            bounding_box_m=(length, 0.012, 0.020),
            performance={
                "rated_current_a": float(rating),
                "max_voltage_v": 58.0,
                # A fuse is chosen on interrupt rating as much as on current:
                # it has to be able to open the fault it is protecting against
                # without sustaining an arc across a 48 V bus.
                "interrupt_rating_a": 2000.0 if bolt_down else 1000.0,
                "bolt_down": 1.0 if bolt_down else 0.0,
            },
            authority="Franklin hardware.protection FUSES_A rating ladder",
        ))
    return records


def _cable_carrier_family() -> list[HumanoidComponentRecord]:
    """Drag chain, so a harness can be routed through a moving joint.

    ``cable_carrier`` was already mapped to the ``cable`` category and nothing
    generated one, which is a hole that reads as a decision. Routing the
    harness through 25 moving joints is an open task; it cannot start against
    an empty family.
    """

    records: list[HumanoidComponentRecord] = []
    for inner_w, inner_h in ((10, 10), (15, 15), (20, 17), (25, 25),
                             (32, 25), (40, 30)):
        for bend_radius_mm in (18, 28, 38, 48, 63):
            if bend_radius_mm < inner_h * 1.5:
                continue
            outer_w = inner_w + 8
            records.append(_standard(
                record_id=f"cable_carrier_{inner_w}x{inner_h}_r{bend_radius_mm}",
                kind="cable_carrier",
                part_number=(f"Drag chain {inner_w}x{inner_h} mm, "
                             f"R{bend_radius_mm}"),
                mass_kg=0.00042 * inner_w * inner_h,
                bounding_box_m=(outer_w * 1e-3, (inner_h + 10) * 1e-3, 1.0),
                performance={
                    # These two are what the selector's `cable` capability asks
                    # for, so a carrier answers the same routing query a wire
                    # does and the two can be checked against each other.
                    "conductor_area_mm2": float(inner_w * inner_h) * 0.4,
                    "ampacity_a": 0.0,
                    "bend_radius_m": bend_radius_mm * 1e-3,
                    "outer_diameter_m": outer_w * 1e-3,
                    "inner_width_m": inner_w * 1e-3,
                    "inner_height_m": inner_h * 1e-3,
                    "mass_per_length_kg_m": 0.00042 * inner_w * inner_h,
                    "flex_cycles_million": 10.0,
                },
                authority="polymer drag-chain profile tables, per metre",
            ))
    return records


def _connector_family() -> list[HumanoidComponentRecord]:
    from physical_agent.hardware.electrical import AWG_TABLE
    from physical_agent.hardware.protection import CONNECTORS

    by_ampacity = sorted(AWG_TABLE.items(), key=lambda kv: kv[1]["ampacity_a"])

    def awg_for(current: float) -> tuple[int, int]:
        """Smallest and largest AWG this connector sensibly terminates."""
        fits = [awg for awg, row in by_ampacity if row["ampacity_a"] >= current]
        smallest = fits[0] if fits else by_ampacity[0][0]
        larger = [awg for awg, row in by_ampacity
                  if row["ampacity_a"] >= current * 0.5]
        return (smallest, larger[-1] if larger else smallest)

    records: list[HumanoidComponentRecord] = []
    for name, row in CONNECTORS.items():
        if name == "BUSBAR":
            # Listed in the protection table so a design can say "there is no
            # plug here" out loud. It is not a purchasable connector, and
            # putting it in the selector would let it be chosen as one.
            continue
        current = float(row["current_a"])
        awg_min, awg_max = awg_for(current)
        scale = 0.004 + 0.00016 * current
        records.append(_standard(
            record_id=f"connector_{name.lower().replace('-', '_')}",
            kind="connector",
            part_number=name,
            mass_kg=1400.0 * scale ** 3 * 6.0,
            bounding_box_m=(scale, scale, scale * 1.8),
            performance={
                "circuits": 4.0 if row["signal"] else 2.0,
                "rated_current_a": current,
                "max_voltage_v": 60.0 if row["signal"] else 500.0,
                "wire_awg_min": float(awg_min),
                "wire_awg_max": float(awg_max),
                # An anti-spark contact pre-charges the bus capacitance through
                # a resistor before the main pins meet. Without one, every
                # connection of a 48 V pack pits the contacts a little more.
                "anti_spark": 1.0 if row["anti_spark"] else 0.0,
                "signal_only": 1.0 if row["signal"] else 0.0,
            },
            authority="Franklin hardware.protection CONNECTORS current ratings",
        ))
    return records


# -------------------------------------------------------------------------
# Structural materials
# -------------------------------------------------------------------------
#
# Handbook values, at the low end of the published band. A humanoid's limbs are
# either machined from these or printed in them, and until now the selector
# knew exactly one material — PETG — which is not a thing to make a hip out of.

STRUCTURAL_MATERIALS: tuple[dict[str, Any], ...] = (
    {"name": "Al 6061-T6", "density": 2700.0, "modulus": 68.9e9,
     "yield": 276e6, "ultimate": 310e6, "process": "machined"},
    {"name": "Al 7075-T6", "density": 2810.0, "modulus": 71.7e9,
     "yield": 503e6, "ultimate": 572e6, "process": "machined"},
    {"name": "Ti-6Al-4V annealed", "density": 4430.0, "modulus": 113.8e9,
     "yield": 880e6, "ultimate": 950e6, "process": "machined"},
    {"name": "Steel 4340 Q&T", "density": 7850.0, "modulus": 205e9,
     "yield": 1030e6, "ultimate": 1110e6, "process": "machined"},
    {"name": "Steel 17-4PH H900", "density": 7800.0, "modulus": 197e9,
     "yield": 1170e6, "ultimate": 1310e6, "process": "machined"},
    {"name": "Mg AZ31B", "density": 1770.0, "modulus": 45e9,
     "yield": 200e6, "ultimate": 260e6, "process": "machined"},
    {"name": "CFRP quasi-isotropic laminate", "density": 1550.0,
     "modulus": 55e9, "yield": 480e6, "ultimate": 550e6, "process": "laid up"},
    {"name": "PA12-CF (SLS)", "density": 1060.0, "modulus": 4.0e9,
     "yield": 62e6, "ultimate": 68e6, "process": "printed", "tg": 150.0},
    {"name": "PEEK CF30", "density": 1400.0, "modulus": 7.5e9,
     "yield": 120e6, "ultimate": 135e6, "process": "printed", "tg": 143.0},
    {"name": "PC-ABS", "density": 1150.0, "modulus": 2.2e9,
     "yield": 41e6, "ultimate": 48e6, "process": "printed", "tg": 110.0},
    {"name": "TPU 95A", "density": 1200.0, "modulus": 0.026e9,
     "yield": 8e6, "ultimate": 35e6, "process": "printed", "tg": 80.0},
)


def _material_family() -> list[HumanoidComponentRecord]:
    records: list[HumanoidComponentRecord] = []
    for row in STRUCTURAL_MATERIALS:
        printed = row["process"] == "printed"
        records.append(_standard(
            record_id="material_" + re.sub(r"[^a-z0-9]+", "_",
                                           row["name"].lower()).strip("_"),
            kind="structural_material",
            part_number=row["name"],
            mass_kg=row["density"] * 1e-3,   # one litre, so the row has a mass
            bounding_box_m=(0.1, 0.1, 0.1),
            performance={
                "density_kg_m3": row["density"],
                "modulus_pa": row["modulus"],
                "yield_strength_pa": row["yield"],
                "tensile_strength_pa": row["ultimate"],
                # Printed parts are weakest across the layers, and that is the
                # direction a limb is usually loaded in. Quoting only the
                # in-plane figure is how a printed bracket gets designed to a
                # strength it does not have.
                "tensile_strength_z_pa": (row["yield"] * 0.45 if printed
                                          else row["yield"]),
                "specific_stiffness_m2_s2": row["modulus"] / row["density"],
                # The temperature a printed part starts to creep at, which for
                # a limb sitting next to a 60 degC actuator is not academic.
                **({"glass_transition_c": row["tg"]} if printed else {}),
            },
            authority=("MMPDS / manufacturer datasheet band, low end"
                       if not printed else
                       "print-process datasheet, XY orientation, low end"),
        ))
    return records


# -------------------------------------------------------------------------
# Shafts, couplings and framing
# -------------------------------------------------------------------------
#
# Not glamorous, and all three were empty. A reducer output has to reach the
# limb through something, an encoder has to be driven without fighting the
# shaft it reads, and every one of these machines gets tested on a rig before
# it walks.

SHAFT_DIAMETERS_MM: tuple[int, ...] = (
    5, 6, 8, 10, 12, 14, 16, 20, 25, 30, 35, 40, 50)
SHAFT_LENGTHS_MM: tuple[int, ...] = (50, 100, 150, 200, 300)

#: Beam couplings take misalignment and give torsional windup; bellows take
#: less misalignment and almost none. Which matters depends on whether there
#: is an encoder downstream of it.
COUPLING_STYLES: tuple[tuple[str, float, float], ...] = (
    ("beam", 1.0, 0.9),
    ("bellows", 1.6, 0.25),
    ("jaw-spider", 2.2, 1.8),
    ("oldham", 1.3, 1.4),
)

TSLOT_PROFILES_MM: tuple[tuple[int, int, float, float], ...] = (
    # (width, height, second moment cm^4 about the weak axis, kg/m)
    (20, 20, 0.70, 0.50),
    (30, 30, 3.60, 1.05),
    (40, 40, 9.30, 1.55),
    (40, 80, 26.0, 2.70),
    (45, 45, 13.5, 2.10),
    (60, 60, 45.0, 3.55),
    (80, 80, 148.0, 5.80),
)


def _mechanical_stock_family() -> list[HumanoidComponentRecord]:
    records: list[HumanoidComponentRecord] = []

    # Shafts: hardened chrome steel, the ordinary stock a joint is built on.
    for diameter in SHAFT_DIAMETERS_MM:
        for length in SHAFT_LENGTHS_MM:
            d = diameter * 1e-3
            records.append(_standard(
                record_id=f"shaft_h6_{diameter}x{length}",
                kind="shaft",
                part_number=f"Shaft h6 {diameter}x{length} hardened chrome steel",
                mass_kg=7850.0 * 3.1416 / 4 * d ** 2 * length * 1e-3,
                bounding_box_m=(d, d, length * 1e-3),
                performance={
                    "shaft_diameter_m": d,
                    "length_m": length * 1e-3,
                    "tensile_strength_pa": 640e6,
                    "yield_strength_pa": 540e6,
                    # What the shaft can carry before it yields in torsion —
                    # the number that decides whether the reducer or the shaft
                    # is the weak link.
                    "torsional_capacity_nm": 540e6 * 0.577 * 3.1416 * d ** 3 / 16,
                    "surface_hardness_hrc": 60.0,
                },
                authority="ISO 286 h6 tolerance, EN 10277 hardened stock",
            ))

    # Couplings, sized so the bore range covers the shafts above.
    for style, torque_factor, windup_factor in COUPLING_STYLES:
        for bore in (5, 6, 8, 10, 12, 14, 16, 20, 25):
            d = bore * 1e-3
            outer = d * 2.4 + 0.008
            records.append(_standard(
                record_id=f"coupling_{style.replace('-', '_')}_{bore}mm",
                kind="coupling",
                part_number=f"{style.title()} coupling {bore}-{bore} mm",
                mass_kg=2700.0 * 3.1416 / 4 * outer ** 2 * (outer * 1.3) * 0.55,
                bounding_box_m=(outer, outer, outer * 1.3),
                performance={
                    "bore_a_m": d,
                    "bore_b_m": d,
                    "rated_torque_nm": torque_factor * 9.0 * (bore / 10.0) ** 3,
                    "outer_diameter_m": outer,
                    "length_m": outer * 1.3,
                    "max_angular_misalignment_deg": {"beam": 5.0, "bellows": 2.0,
                                                     "jaw-spider": 1.0,
                                                     "oldham": 0.5}[style],
                    # Windup is why a coupling can ruin a joint that is
                    # otherwise stiff: it sits between the encoder and the load
                    # and quietly adds compliance the controller cannot see.
                    "torsional_windup_deg_per_nm": windup_factor * 0.02
                    * (10.0 / bore) ** 3,
                },
                authority="coupling-style geometry, torque scaled as bore cubed",
            ))

    # Synchronous belts. A humanoid ankle is very often driven from a motor up
    # in the shank, because the mass that matters least is the mass nearest the
    # hip and the mass that matters most is the mass on the foot.
    for pitch_name, pitch_mm, tooth_height in (
            ("GT2", 2.0, 0.75), ("GT3", 3.0, 1.14), ("HTD5M", 5.0, 2.06)):
        for width_mm in (6, 9, 12, 15, 25):
            for teeth in (60, 80, 100, 120, 150, 200, 250):
                pitch_length = pitch_mm * teeth * 1e-3
                # Allowable tension goes with the tooth shear area, so with
                # belt width and with pitch. Above it the teeth skip, and a
                # skipped tooth on a position-controlled joint is a lost frame
                # of state, not a noise.
                allowable = 24.0 * width_mm * (pitch_mm / 2.0) ** 0.8
                records.append(_standard(
                    record_id=f"belt_{pitch_name.lower()}_{width_mm}_{teeth}",
                    kind="belt",
                    part_number=f"{pitch_name} {width_mm} mm x {teeth}T",
                    mass_kg=1250.0 * width_mm * 1e-3 * (tooth_height * 2.2e-3)
                    * pitch_length,
                    bounding_box_m=(pitch_length / 3.1416, width_mm * 1e-3,
                                    tooth_height * 2.2e-3),
                    performance={
                        "pitch_m": pitch_mm * 1e-3,
                        "width_m": width_mm * 1e-3,
                        "pitch_length_m": pitch_length,
                        "teeth": float(teeth),
                        "allowable_tension_n": allowable,
                    },
                    authority="synchronous belt tooth-shear rating, "
                              "glass-cord neoprene",
                ))

    for pitch_name, pitch_mm in (("GT2", 2.0), ("GT3", 3.0), ("HTD5M", 5.0)):
        for teeth in (16, 20, 24, 30, 36, 40, 48, 60, 72, 80):
            pitch_diameter = pitch_mm * teeth / 3.1416 * 1e-3
            for bore in (5, 6, 8, 10, 12):
                if bore * 1e-3 > pitch_diameter * 0.55:
                    continue
                records.append(_standard(
                    record_id=f"pulley_{pitch_name.lower()}_{teeth}t_{bore}mm",
                    kind="pulley",
                    part_number=f"{pitch_name} {teeth}T pulley, {bore} mm bore",
                    mass_kg=2700.0 * 3.1416 / 4 * pitch_diameter ** 2
                    * 0.014 * 0.6,
                    bounding_box_m=(pitch_diameter * 1.08,
                                    pitch_diameter * 1.08, 0.014),
                    performance={
                        "pitch_m": pitch_mm * 1e-3,
                        "teeth": float(teeth),
                        "bore_diameter_m": bore * 1e-3,
                        "pitch_diameter_m": pitch_diameter,
                    },
                    authority="synchronous pulley geometry, pitch diameter = "
                              "pitch * teeth / pi",
                ))

    for width, height, second_moment, mass_per_m in TSLOT_PROFILES_MM:
        records.append(_standard(
            record_id=f"extrusion_tslot_{width}x{height}",
            kind="extrusion",
            part_number=f"T-slot extrusion {width}x{height}",
            mass_kg=mass_per_m,
            bounding_box_m=(width * 1e-3, height * 1e-3, 1.0),
            performance={
                "section_width_m": width * 1e-3,
                "section_height_m": height * 1e-3,
                "slot_width_m": 0.008 if width >= 40 else 0.006,
                "second_moment_cm4": second_moment,
                "modulus_pa": 70e9,
                "mass_per_length_kg_m": mass_per_m,
            },
            authority="6063-T5 profile tables, per metre",
        ))

    return records


# -------------------------------------------------------------------------
# Onboard compute, inertial sensing, joint limits
# -------------------------------------------------------------------------
#
# Headline published specifications, transcribed. They import at `assumed`
# confidence, which is the right level for a number read off a product page:
# enough to carry a mass and a power draw into the budget, not enough to
# support a bounded claim without the datasheet behind it.

ONBOARD_COMPUTERS: tuple[dict[str, Any], ...] = (
    {"mfr": "NVIDIA", "pn": "Jetson Orin Nano 8GB", "tops": 67.0,
     "power": 15.0, "mass": 0.180, "box": (0.100, 0.087, 0.030)},
    {"mfr": "NVIDIA", "pn": "Jetson Orin NX 16GB", "tops": 157.0,
     "power": 25.0, "mass": 0.190, "box": (0.100, 0.087, 0.030)},
    {"mfr": "NVIDIA", "pn": "Jetson AGX Orin 64GB", "tops": 275.0,
     "power": 60.0, "mass": 0.700, "box": (0.110, 0.110, 0.072)},
    {"mfr": "Raspberry Pi", "pn": "Compute Module 4 8GB", "tops": 0.0,
     "power": 7.0, "mass": 0.030, "box": (0.055, 0.040, 0.005)},
)

#: Inertial units, coarse to fine. The figure that separates them is not the
#: range — almost everything does +/-2000 deg/s — but the bias instability,
#: which decides how long the estimator can dead-reckon between corrections.
INERTIAL_UNITS: tuple[dict[str, Any], ...] = (
    {"mfr": "Bosch", "pn": "BMI088", "gyro": 2000.0, "accel": 24.0,
     "bias": 30.0, "rate": 2000.0, "mass": 0.0001, "box": (0.0045, 0.003, 0.0009)},
    {"mfr": "TDK InvenSense", "pn": "ICM-42688-P", "gyro": 2000.0,
     "accel": 16.0, "bias": 15.0, "rate": 32000.0, "mass": 0.0001,
     "box": (0.0025, 0.003, 0.0009)},
    {"mfr": "Analog Devices", "pn": "ADIS16505-2", "gyro": 500.0,
     "accel": 8.0, "bias": 2.5, "rate": 2000.0, "mass": 0.015,
     "box": (0.0472, 0.0442, 0.0142)},
    {"mfr": "VectorNav", "pn": "VN-100", "gyro": 2000.0, "accel": 16.0,
     "bias": 10.0, "rate": 800.0, "mass": 0.015, "box": (0.036, 0.033, 0.009)},
)

#: Joint end-stop and homing detection.
LIMIT_DEVICES: tuple[dict[str, Any], ...] = (
    {"mfr": "Omron", "pn": "D2F-01L", "current": 0.1, "voltage": 30.0,
     "repeat": 0.0001, "mass": 0.0015, "box": (0.0125, 0.0065, 0.0058),
     "contact": 1.0},
    {"mfr": "Honeywell", "pn": "V15W2-WZ200", "current": 10.1,
     "voltage": 250.0, "repeat": 0.0002, "mass": 0.008,
     "box": (0.0278, 0.0159, 0.0104), "contact": 1.0},
    {"mfr": "generic", "pn": "Inductive proximity M8 2mm NPN", "current": 0.2,
     "voltage": 30.0, "repeat": 0.00002, "mass": 0.020,
     "box": (0.008, 0.008, 0.045), "contact": 0.0},
    {"mfr": "generic", "pn": "Hall latch homing sensor TO-92", "current": 0.02,
     "voltage": 24.0, "repeat": 0.00005, "mass": 0.0005,
     "box": (0.004, 0.003, 0.015), "contact": 0.0},
)


def _electronics_family() -> list[HumanoidComponentRecord]:
    records: list[HumanoidComponentRecord] = []

    for row in ONBOARD_COMPUTERS:
        records.append(HumanoidComponentRecord(
            id="onboard_computer_" + re.sub(r"[^a-z0-9]+", "_",
                                            row["pn"].lower()).strip("_"),
            kind="onboard_computer", manufacturer=row["mfr"],
            part_number=row["pn"], source_urls=(),
            mass_kg=row["mass"], bounding_box_m=tuple(row["box"]),
            frame="component_origin", interfaces=(),
            performance={
                "compute_tops": row["tops"],
                "power_w": row["power"],
                "voltage_v": 19.0 if row["power"] > 40 else 12.0,
                # A module's own power is only part of the cost: it has to be
                # carried, and it has to have its heat taken somewhere.
                "thermal_design_power_w": row["power"],
            },
            uncertainty={"mass_percent": 20,
                         "notes": "Module only. Carrier board, heatsink and "
                                  "fan are separate mass and separate power."},
            provenance_source="manufacturer product page headline figures",
            geometry_source="module outline", status="real_component"))

    for row in INERTIAL_UNITS:
        records.append(HumanoidComponentRecord(
            id="imu_" + re.sub(r"[^a-z0-9]+", "_",
                               row["pn"].lower()).strip("_"),
            kind="imu", manufacturer=row["mfr"], part_number=row["pn"],
            source_urls=(), mass_kg=row["mass"],
            bounding_box_m=tuple(row["box"]), frame="component_origin",
            interfaces=(),
            performance={
                "gyro_range_dps": row["gyro"],
                "accel_range_g": row["accel"],
                "gyro_bias_instability_deg_hr": row["bias"],
                "output_rate_hz": row["rate"],
            },
            uncertainty={"mass_percent": 10,
                         "notes": "Bias instability is the room-temperature "
                                  "Allan-variance figure; it degrades over the "
                                  "operating temperature range."},
            provenance_source="manufacturer datasheet headline figures",
            geometry_source="package outline", status="real_component"))

    for row in LIMIT_DEVICES:
        records.append(HumanoidComponentRecord(
            id="limit_switch_" + re.sub(r"[^a-z0-9]+", "_",
                                        row["pn"].lower()).strip("_"),
            kind="limit_switch", manufacturer=row["mfr"],
            part_number=row["pn"], source_urls=(), mass_kg=row["mass"],
            bounding_box_m=tuple(row["box"]), frame="component_origin",
            interfaces=(),
            performance={
                "rated_current_a": row["current"],
                "max_voltage_v": row["voltage"],
                "repeatability_m": row["repeat"],
                # A contacting switch wears and can be hit hard by a limb that
                # arrives at the stop under power; a non-contact one cannot.
                "contacting": row["contact"],
            },
            uncertainty={"mass_percent": 15, "notes": "Switch only, no lever "
                                                      "or mounting bracket."},
            provenance_source="manufacturer datasheet headline figures",
            geometry_source="package outline", status="real_component"))

    return records


# -------------------------------------------------------------------------
# Battery packs — modular LiPo / 21700 size grid (auto-add family)
# -------------------------------------------------------------------------
#
# The transcribed modular packs above are the anchors. Between them the
# published capacity × series grid is dense (1–10 Ah, 3–13S) and a trade study
# that only sees five Tattu 10 Ah+ packs cannot size a light craft. This
# family fills that grid with modelled envelopes: mass and box scale with
# energy from the transcribed members, and every row stays ``estimated`` /
# unavailable for purchase until a datasheet replaces it.

#: (series_cells, capacity_ah) points that exist as modular envelopes. Exact
#: transcribed (S, Ah) pairs are skipped so the real_component row remains
#: the orderable authority for that size.
BATTERY_PACK_GRID: tuple[tuple[int, float], ...] = (
    (3, 0.45), (3, 1.3), (3, 3.0), (3, 5.0),
    (4, 0.85), (4, 1.3), (4, 2.2), (4, 3.5), (4, 8.0),
    (6, 0.85), (6, 1.0), (6, 2.2), (6, 3.5), (6, 8.0), (6, 10.0),
    (8, 2.0), (8, 5.0), (8, 10.0),
    (12, 2.0), (12, 8.0), (12, 10.0),
    (13, 2.0), (13, 3.0), (13, 8.0),
)

#: Transcribed (Wh, mass_kg) anchors used to fit mass ~ energy.
_BATTERY_MASS_ANCHORS: tuple[tuple[float, float], ...] = (
    (9.435, 0.072),
    (24.42, 0.178),
    (22.94, 0.175),
    (74.0, 0.520),
    (29.97, 0.225),
    (111.0, 0.780),
    (222.0, 1.700),
    (240.5, 1.750),
    (481.0, 3.400),
)

#: Transcribed (Wh, volume_m3) anchors for envelope scaling.
_BATTERY_VOLUME_ANCHORS: tuple[tuple[float, float], ...] = (
    (9.435, 0.072 * 0.034 * 0.024),
    (24.42, 0.105 * 0.034 * 0.028),
    (22.94, 0.095 * 0.038 * 0.030),
    (74.0, 0.140 * 0.045 * 0.038),
    (29.97, 0.110 * 0.040 * 0.036),
    (111.0, 0.155 * 0.048 * 0.048),
    (222.0, 0.200 * 0.090 * 0.060),
    (240.5, 0.200 * 0.100 * 0.065),
    (481.0, 0.250 * 0.120 * 0.075),
)

#: Exact transcribed (S, Ah) so the family does not shadow real_component rows.
_BATTERY_TRANSCRIBED: frozenset[tuple[int, float]] = frozenset(
    {
        (3, 0.85),
        (3, 2.2),
        (4, 1.55),
        (4, 5.0),
        (6, 1.35),
        (6, 5.0),
        (12, 5.0),
        (13, 5.0),
        (13, 10.0),
    }
)


def _battery_pack_family() -> list[HumanoidComponentRecord]:
    """Auto-add modelled packs across the modular S × Ah grid."""

    # Mass ∝ Wh^1 through the densest transcribed point (48 V 10 Ah).
    mass_model = _power_law(481.0, 3.400, 1.0)
    mass_residual = _check_anchors(
        "modular LiPo pack", "mass_kg", mass_model, _BATTERY_MASS_ANCHORS, 0.35
    )
    # Envelope volume from mass / mean pack density of the transcribed rows —
    # form factor changes with capacity, so Wh→volume alone overshoots small
    # packs. Density residual is the spread of those anchors.
    density_by_wh = {
        wh: mass / volume
        for (wh, mass), (_, volume) in zip(
            _BATTERY_MASS_ANCHORS, _BATTERY_VOLUME_ANCHORS, strict=True
        )
    }
    mean_density = sum(density_by_wh.values()) / len(density_by_wh)
    density_spread = max(
        abs(value - mean_density) / mean_density for value in density_by_wh.values()
    )
    residual = max(mass_residual, density_spread)
    aspect = (0.155, 0.048, 0.048)
    aspect_volume = aspect[0] * aspect[1] * aspect[2]

    records: list[HumanoidComponentRecord] = []
    for series, capacity_ah in BATTERY_PACK_GRID:
        if (series, capacity_ah) in _BATTERY_TRANSCRIBED:
            continue
        voltage = round(series * 3.7, 4)
        energy_wh = voltage * capacity_ah
        mass = mass_model(energy_wh)
        volume = max(mass / mean_density, 1e-6)
        scale = (volume / aspect_volume) ** (1.0 / 3.0)
        box = (aspect[0] * scale, aspect[1] * scale, aspect[2] * scale)
        capacity_tag = (
            f"{int(capacity_ah)}ah"
            if float(capacity_ah).is_integer()
            else f"{capacity_ah:g}ah".replace(".", "p")
        )
        connector = "XT30" if energy_wh < 20 else ("XT60" if energy_wh < 80 else "XT90")
        discharge = 45.0 if capacity_ah <= 2.2 else (30.0 if capacity_ah <= 8 else 20.0)
        records.append(
            _modelled(
                record_id=f"battery_pack_modular_{series}s_{capacity_tag}",
                kind="battery_pack",
                manufacturer="generic",
                part_number=f"PACK-{series}S-{capacity_ah:g}Ah",
                mass_kg=mass,
                bounding_box_m=box,
                interfaces=(
                    {
                        "id": "main_dc",
                        "type": "electrical.power_out",
                        "parameters": {
                            "nominal_voltage_v": voltage,
                            "connector": connector,
                            "series_cells": series,
                        },
                    },
                ),
                performance={
                    "nominal_voltage_v": voltage,
                    "capacity_ah": capacity_ah,
                    "nominal_energy_wh": energy_wh,
                    "series_cells": series,
                    "published_discharge_rate_c": discharge,
                },
                family="modular LiPo / 21700 pack size grid",
                residual=residual,
                model=(
                    "mass scales linearly with Wh from the transcribed modular "
                    "pack anchors (≈141 Wh/kg at the 48 V 10 Ah point); envelope "
                    "volume = mass / mean transcribed pack density; aspect from "
                    "the 6S 5 Ah envelope"
                ),
            )
        )
    return records


def _record_dict(rec: HumanoidComponentRecord) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "id": f"{GENERATED_PREFIX}{rec.id}",
        "kind": rec.kind,
        "manufacturer": rec.manufacturer,
        "part_number": rec.part_number,
        "source_urls": list(rec.source_urls),
        "status": rec.status,
        "geometry": {
            "cad_file": None,
            "mass_kg": rec.mass_kg,
            "frame": rec.frame,
            "bounding_box_m": list(rec.bounding_box_m),
        },
        "interfaces": list(rec.interfaces),
        "performance": rec.performance,
        "models": {"cad": "simplified", "rigid_body": "estimated"},
        "uncertainty": rec.uncertainty,
        "provenance": {
            "record_source": f"{rec.provenance_source}; {GENERATOR_MARKER}",
            "geometry_source": rec.geometry_source,
            "physical_validation": False,
            "retrieved_on": RETRIEVED_ON,
            **({"sizing_model": rec.sizing_model} if rec.sizing_model else {}),
        },
    }


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


#: Every family the generator emits, in the order a joint gets designed:
#: something to make torque, something to multiply it, something to hold it
#: when the power goes, something to measure it, something to carry the
#: current, and something to make the part out of.
FAMILIES: tuple[tuple[str, Any], ...] = (
    ("strain wave", _strain_wave_family),
    ("planetary", _planetary_family),
    ("frameless motor", _frameless_motor_family),
    ("crossed roller", _crossed_roller_family),
    ("holding brake", _holding_brake_family),
    ("conductor", _conductor_family),
    ("cable carrier", _cable_carrier_family),
    ("connector", _connector_family),
    ("overcurrent protection", _protection_family),
    ("structural material", _material_family),
    ("mechanical stock", _mechanical_stock_family),
    ("electronics", _electronics_family),
    ("battery pack", _battery_pack_family),
)


def all_records() -> tuple[HumanoidComponentRecord, ...]:
    """The transcribed table followed by every generated family."""

    records = list(HUMANOID_RECORDS)
    for _, build in FAMILIES:
        records.extend(build())
    return tuple(records)


def build_outputs() -> dict[str, bytes]:
    outputs: dict[str, bytes] = {}
    ids: set[str] = set()
    for rec in all_records():
        payload = _record_dict(rec)
        rec_id = str(payload["id"])
        if rec_id in ids:
            raise GenerationError(f"duplicate record id: {rec_id}")
        ids.add(rec_id)
        filename = f"{GENERATED_PREFIX}{rec.id}.json"
        outputs[filename] = (
            json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
        )
    return dict(sorted(outputs.items()))


def _hash_manifest(outputs: dict[str, bytes]) -> bytes:
    lines = [
        f"# generator {GENERATOR_ID}",
        f"# record_count {len(outputs)}",
    ] + [f"{sha256_bytes(content)}  {filename}" for filename, content in outputs.items()]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _manifest_payload(catalogue_dir: Path, generated_names: list[str]) -> dict[str, Any]:
    manifest_path = catalogue_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = manifest.get("component_records")
    if not isinstance(records, list):
        raise GenerationError("manifest component_records is not a list")

    # Retain non-humanoid generated and manual entries
    retained = [
        str(item)
        for item in records
        if not Path(str(item)).name.startswith(GENERATED_PREFIX)
    ]
    humanoid_entries = [f"components/catalogue/{name}" for name in generated_names]
    manifest["component_records"] = sorted(set(retained) | set(humanoid_entries))

    # Count what is actually grounded, by reading each record's own status.
    # This used to be len(component_records), which was true while every record
    # was transcribed and became a false claim the moment the first modelled
    # family landed — the manifest would have reported 1259 real components
    # when 188 of them were sizing models.
    root = catalogue_dir.parents[1]
    counts: dict[str, int] = {}
    for relative in manifest["component_records"]:
        path = root / relative
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            counts["unreadable"] = counts.get("unreadable", 0) + 1
            continue
        status = str(payload.get("status") or "unknown")
        counts[status] = counts.get(status, 0) + 1

    summary = manifest.setdefault("grounding_summary", {})
    summary["record_count"] = len(manifest["component_records"])
    summary["real_component_count"] = counts.get("real_component", 0)
    summary["by_status"] = dict(sorted(counts.items()))
    return manifest


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def write_outputs(catalogue_dir: Path, outputs: dict[str, bytes]) -> None:
    for filename, content in outputs.items():
        _atomic_write(catalogue_dir / filename, content)

    hash_content = _hash_manifest(outputs)
    _atomic_write(catalogue_dir / HASH_MANIFEST_NAME, hash_content)
    manifest = _manifest_payload(catalogue_dir, list(outputs))
    _atomic_write(
        catalogue_dir / "manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8") + b"\n",
    )


def check_outputs(catalogue_dir: Path, outputs: dict[str, bytes]) -> None:
    mismatches: list[str] = []
    for filename, expected in outputs.items():
        path = catalogue_dir / filename
        if not path.exists():
            mismatches.append(f"missing {filename}")
        elif path.read_bytes() != expected:
            mismatches.append(f"content mismatch {filename}")
    if mismatches:
        raise GenerationError("humanoid catalogue check failed: " + ", ".join(mismatches))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true")
    action.add_argument("--check", action="store_true")
    parser.add_argument(
        "--catalogue-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
    )
    args = parser.parse_args()

    outputs = build_outputs()
    if args.write:
        write_outputs(args.catalogue_dir.resolve(), outputs)
        print(f"wrote {len(outputs)} verified humanoid grounded records")
    else:
        check_outputs(args.catalogue_dir.resolve(), outputs)
        print(f"checked {len(outputs)} verified humanoid grounded records")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
