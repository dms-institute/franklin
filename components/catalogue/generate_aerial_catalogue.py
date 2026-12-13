#!/usr/bin/env python3
"""Generate grounded battery and UAV-powertrain records.

The live manufacturer sites are deliberately separated from normal generation:

* ``--refresh`` fetches official pages and writes a small, reviewable JSONL
  snapshot containing only extracted engineering facts and a hash of each page.
* ``--write`` converts that committed snapshot into Component records.
* ``--check`` proves that the committed records, manifest, and hashes are exactly
  reproducible without network access.

No product designation is synthesized.  Pages without a published designation,
mass, and usable envelope are rejected.  Propeller thickness is the one explicit
geometry estimate: the catalogue stores a swept rotor envelope and marks its
axial thickness as estimated rather than treating pitch as physical thickness.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import tempfile
import urllib.request
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

RETRIEVED_ON = "2026-07-28"
GENERATED_PREFIX = "aerial_generated_"
HASH_MANIFEST_NAME = "aerial_generated_hashes.sha256"
SNAPSHOT_NAME = "aerial_source_snapshot.jsonl"
GENERATOR_ID = "components/catalogue/generate_aerial_catalogue.py"
GENERATOR_MARKER = f"generated deterministically by {GENERATOR_ID}"
USER_AGENT = "Franklin-PIDE-grounded-catalogue/1.0"

TMOTOR_CATEGORY_URLS = {
    "brushless_motor": (
        "https://uav-en.tmotor.com/Multirotor/Motors/",
        "https://uav-en.tmotor.com/Fixed/Motors/",
    ),
    "electronic_speed_controller": (
        "https://uav-en.tmotor.com/Multirotor/ESC/",
        "https://uav-en.tmotor.com/Fixed/AT_ESCS/",
    ),
    "propeller": (
        "https://uav-en.tmotor.com/Multirotor/Propellers/",
        "https://uav-en.tmotor.com/Fixed/Propellers/",
    ),
}
MOLICEL_INDEX_URLS = (
    "https://www.molicel.com/product/",
    "https://www.molicel.com/product/page/2/",
)
MOLICEL_SEED_URLS = (
    "https://www.molicel.com/product/inr-21700-p45b/",
    "https://www.molicel.com/product/inr-21700-p50b/",
    "https://www.molicel.com/product/inr-21700-p60c/",
    "https://www.molicel.com/product/inr-21700-m65a/",
)
#: Tattu's UAV scrape historically started at 10 Ah, so the lightest pack was
#: ~1.35 kg and forced every small multirotor heavy. Modular 3S–6S packs
#: (0.85–5 Ah) are now transcribed under the franklin modular standard, and
#: ``generate_humanoid_catalogue`` auto-adds the denser S×Ah grid as modelled
#: rows (``available=False``). Aerial sizing still loads only
#: ``real_component`` packs — the modular small packs close the light-craft
#: gap without inventing vendor SKUs.
#:
#: The Tattu tuple is kept plural, and a dead category is skipped rather than
#: fatal, so adding a working vendor source later is a one-line change.
TATTU_CATEGORY_URLS = (
    "https://genstattu.com/uav-drone-batteries/",
)

PRODUCT_URL_RE = re.compile(r'https://uav-en\.tmotor\.com/[^"\s<>]+/\d+\.html', re.IGNORECASE)
MOLICEL_URL_RE = re.compile(
    r"https://www\.molicel\.com/product/(?!page/|series/|application/|form/|model-type/)"
    r"[a-z0-9-]+/",
    re.IGNORECASE,
)
TATTU_URL_RE = re.compile(
    r"https://(?:www\.)?genstattu\.com/[a-z0-9][a-z0-9._+%-]*/?",
    re.IGNORECASE,
)
TAG_RE = re.compile(r"<[^>]+>")
ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.IGNORECASE | re.DOTALL)
CELL_RE = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.IGNORECASE | re.DOTALL)


class GenerationError(RuntimeError):
    """Manufacturer extraction or deterministic output validation failed."""


@dataclass(frozen=True)
class SourceRecord:
    id: str
    kind: str
    manufacturer: str
    part_number: str
    source_url: str
    source_sha256: str
    mass_kg: float
    bounding_box_m: tuple[float, float, float]
    frame: str
    performance: dict[str, Any]
    interface_parameters: dict[str, Any]
    source_fields: dict[str, str]
    geometry_note: str
    geometry_estimated: bool = False


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _text(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>", " ", fragment, flags=re.IGNORECASE)
    return " ".join(html.unescape(TAG_RE.sub(" ", fragment)).split())


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    if not slug:
        raise GenerationError(f"cannot create an id from {value!r}")
    return slug


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def _heading(page: str) -> str:
    for pattern in (
        r"<h1\b[^>]*>(.*?)</h1>",
        r"<title\b[^>]*>(.*?)</title>",
    ):
        match = re.search(pattern, page, re.IGNORECASE | re.DOTALL)
        if match and (value := _text(match.group(1))):
            return value.strip(" -|")
    raise GenerationError("manufacturer page has no product heading")


def _table_pairs(page: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for row in ROW_RE.findall(page):
        cells = [_text(item) for item in CELL_RE.findall(row)]
        cells = [item for item in cells if item]
        for index in range(0, len(cells) - 1, 2):
            pairs.append((cells[index], cells[index + 1]))
    return pairs


def _dt_dd_pairs(page: str) -> list[tuple[str, str]]:
    blocks = re.findall(
        r'<div\b[^>]*class="[^"]*product-specs-item[^"]*"[^>]*>(.*?)</div>\s*</div>',
        page,
        re.IGNORECASE | re.DOTALL,
    )
    pairs: list[tuple[str, str]] = []
    for block in blocks:
        key = re.search(r"<dt\b[^>]*>(.*?)</dt>", block, re.IGNORECASE | re.DOTALL)
        value = re.search(r"<dd\b[^>]*>(.*?)</dd>", block, re.IGNORECASE | re.DOTALL)
        if key and value:
            pairs.append((_text(key.group(1)), _text(value.group(1))))
    if pairs:
        return pairs
    # WordPress markup changes should fail visibly rather than returning an
    # empty catalogue; this fallback is still constrained to adjacent dt/dd.
    return [
        (_text(key), _text(value))
        for key, value in re.findall(
            r"<dt\b[^>]*>(.*?)</dt>.*?<dd\b[^>]*>(.*?)</dd>",
            page,
            re.IGNORECASE | re.DOTALL,
        )
    ]


def _normal(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _find_values(
    pairs: Iterable[tuple[str, str]],
    required: tuple[str, ...],
    forbidden: tuple[str, ...] = (),
) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for label, value in pairs:
        key = _normal(label)
        if all(term in key for term in required) and not any(term in key for term in forbidden):
            found.append((label, value))
    return found


def _first_number(value: str) -> float | None:
    match = re.search(r"(?<![A-Za-z])(-?\d+(?:\.\d+)?)", value.replace(",", ""))
    return float(match.group(1)) if match else None


def _mass_kg(value: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g)\b", value, re.IGNORECASE)
    if not match:
        return None
    amount = float(match.group(1))
    return amount if match.group(2).lower() == "kg" else amount / 1000.0


def _mass_from_field(label: str, value: str) -> float | None:
    direct = _mass_kg(value)
    if direct is not None:
        return direct
    amount = _first_number(value)
    if amount is None:
        return None
    unit = re.search(r"(kg|g)\s*\)", label, re.IGNORECASE)
    if unit is None:
        unit = re.search(r"\b(kg|g)\b", label, re.IGNORECASE)
    if unit is None:
        return None
    return amount if unit.group(1).lower() == "kg" else amount / 1000.0


def _millimetre_dimensions(value: str) -> tuple[float, ...] | None:
    cleaned = value.replace("×", "x").replace("*", "x").replace("Φ", "")
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)"
        r"(?:\s*x\s*(\d+(?:\.\d+)?))?\s*mm\b",
        cleaned,
        re.IGNORECASE,
    )
    if not match:
        return None
    return tuple(float(item) for item in match.groups() if item is not None)


def _dimensions_from_field(label: str, value: str) -> tuple[float, ...] | None:
    direct = _millimetre_dimensions(value)
    if direct is not None:
        return direct
    if re.search(r"(?:\(|\b)mm(?:\)|\b)", label, re.IGNORECASE):
        return _millimetre_dimensions(f"{value} mm")
    return None


def _inch_propeller(value: str) -> tuple[float, float] | None:
    cleaned = value.replace("×", "x").replace("*", "x")
    match = re.search(r"(?<!\d)(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)", cleaned)
    if not match:
        return None
    diameter, pitch = (float(match.group(1)), float(match.group(2)))
    if not (2.0 <= diameter <= 100.0 and 1.0 <= pitch <= 50.0):
        return None
    return diameter, pitch


def _inch_or_mm(value: str) -> float | None:
    """Read a length published as ``16.4inch（416.56mm）`` and return inches.

    The millimetre figure in brackets is the manufacturer's own conversion, so
    it is preferred when present: it avoids re-deriving a number the vendor has
    already stated, and it is the one that matches their drawings.
    """

    millimetres = re.search(r"(\d+(?:\.\d+)?)\s*mm", value, re.IGNORECASE)
    if millimetres:
        return float(millimetres.group(1)) / 25.4
    inches = re.search(r"(\d+(?:\.\d+)?)\s*(?:inch|in\b|\")", value, re.IGNORECASE)
    if inches:
        return float(inches.group(1))
    return None


def _propeller_from_fields(
    pairs: Iterable[tuple[str, str]],
) -> tuple[float, float] | None:
    """Diameter and pitch from their own table rows, in inches.

    Most T-MOTOR propellers encode size in the model name — ``AUZ17*12`` — and
    :func:`_inch_propeller` reads that. A whole series does not: ``MF1604VP``
    and ``MS1503`` publish Diameter and Pitch as separate fields, so parsing
    only the name dropped every one of them. That is why the catalogue held
    nothing under 17 inches while the manufacturer sells down to 15, and why a
    45 g motor had no propeller it could turn.
    """

    diameter = pitch = None
    for label, value in pairs:
        normal = _normal(label)
        if diameter is None and "diameter" in normal:
            diameter = _inch_or_mm(value)
        elif pitch is None and "pitch" in normal:
            pitch = _inch_or_mm(value)
    if diameter is None or pitch is None:
        return None
    if not (2.0 <= diameter <= 100.0 and 0.5 <= pitch <= 50.0):
        return None
    return diameter, pitch


def _unique_number(pairs: Iterable[tuple[str, str]], terms: tuple[str, ...]) -> float | None:
    values = {
        number
        for _, value in _find_values(pairs, terms)
        if (number := _first_number(value)) is not None
    }
    return next(iter(values)) if len(values) == 1 else None


def _kv_rpm_per_v(pairs: Iterable[tuple[str, str]], *fallback_text: str) -> float | None:
    """Extract motor KV from the field that names KV, never its prop value.

    Several T-MOTOR tables put ``AT3530 ... KV580`` in the *label* and
    ``APC 13*8`` in the value. The generic number extractor previously read
    13 from the propeller designation and stored it as 13 rpm/V. Constraining
    this parser to an explicit ``KV<number>`` token (or a field named exactly
    KV) keeps those two quantities separate.
    """

    values: set[float] = set()
    for label, value in pairs:
        for text in (label, value):
            match = re.search(r"\bKV\s*[:=]?\s*(\d{2,5}(?:\.\d+)?)\b", text, re.I)
            if match:
                values.add(float(match.group(1)))
        if _normal(label) in {"kv", "motor kv", "kv value"}:
            number = _first_number(value)
            if number is not None:
                values.add(number)
    for text in fallback_text:
        match = re.search(r"\bKV\s*[:=]?\s*(\d{2,5}(?:\.\d+)?)\b", text, re.I)
        if match:
            values.add(float(match.group(1)))
    plausible = {value for value in values if 50.0 <= value <= 10000.0}
    return next(iter(plausible)) if len(plausible) == 1 else None


def _tmotor_record(kind: str, url: str, payload: bytes) -> SourceRecord | None:
    page = payload.decode("utf-8", errors="replace")
    title = _heading(page)
    title = re.sub(r"\s+[-|]\s+T[- ]?MOTOR.*$", "", title, flags=re.IGNORECASE).strip()
    pairs = _table_pairs(page)
    if not pairs or not title or len(title) > 100:
        return None

    mass_candidates = _find_values(
        pairs,
        ("weight",),
        ("package", "system", "takeoff"),
    )
    mass_pair = next(
        (
            (label, value, mass)
            for label, value in mass_candidates
            if (mass := _mass_from_field(label, value))
        ),
        None,
    )
    if mass_pair is None:
        return None
    mass_label, mass_value, mass = mass_pair

    performance: dict[str, Any] = {}
    interface: dict[str, Any] = {}
    source_fields: dict[str, str] = {mass_label: mass_value}

    if kind == "propeller":
        designation_text = " ".join(
            [title] + [value for label, value in pairs if "model" in _normal(label)]
        )
        prop_size = _inch_propeller(designation_text)
        if prop_size is None:
            prop_size = _propeller_from_fields(pairs)
        if prop_size is None:
            return None
        diameter_in, pitch_in = prop_size
        diameter_m = round(diameter_in * 0.0254, 7)
        # Swept-disc thickness is not blade pitch. This estimate is explicit and
        # only provides a positive collision/display envelope until blade CAD is
        # imported by a later adapter.
        axial_m = round(max(0.004, diameter_m * 0.025), 7)
        bounds = (diameter_m, diameter_m, axial_m)
        frame = "rotor_axis"
        geometry_note = (
            f"published {diameter_in:g} in diameter; swept-disc axial envelope "
            "estimated as max(4 mm, 2.5% diameter)"
        )
        source_fields["designation diameter/pitch"] = f"{diameter_in:g}x{pitch_in:g} in"
        performance.update(
            diameter_m=diameter_m,
            pitch_m=round(pitch_in * 0.0254, 7),
        )
        interface["diameter_m"] = diameter_m
        estimated = True
    else:
        dimension_pairs = []
        for label, value in pairs:
            key = _normal(label)
            if "package" in key or "propeller" in key:
                continue
            if any(term in key for term in ("motor size", "motor dimension", "dimensions", "size")):
                dimension_pairs.append((label, value))
        dimension_pair = next(
            (
                (label, value, dims)
                for label, value in dimension_pairs
                if (dims := _dimensions_from_field(label, value))
            ),
            None,
        )
        if dimension_pair is None:
            return None
        dim_label, dim_value, dimensions = dimension_pair
        if len(dimensions) == 2:
            diameter, length = dimensions
            bounds = (diameter / 1000.0, diameter / 1000.0, length / 1000.0)
        elif len(dimensions) == 3:
            bounds = tuple(item / 1000.0 for item in dimensions)
        else:
            return None
        bounds = tuple(round(item, 8) for item in bounds)
        frame = "component_origin"
        geometry_note = f"published {dim_value} from field {dim_label!r}"
        source_fields[dim_label] = dim_value
        estimated = False

    kv_rpm_per_v = _kv_rpm_per_v(pairs, title)
    if kv_rpm_per_v is not None:
        performance["kv_rpm_per_v"] = kv_rpm_per_v
        matched = _find_values(pairs, ("kv",))
        if matched:
            source_fields[matched[0][0]] = matched[0][1]

    for terms, target, scale in (
        (("peak current",), "peak_current_a", 1.0),
        (("continuous current",), "continuous_current_a", 1.0),
        (("max power",), "max_power_w", 1.0),
        (("max thrust",), "max_thrust_n", 9.80665),
    ):
        value = _unique_number(pairs, terms)
        if value is not None:
            performance[target] = round(value * scale, 6)
            matched = _find_values(pairs, terms)
            if matched:
                source_fields[matched[0][0]] = matched[0][1]

    cells = _find_values(pairs, ("rated voltage",))
    if cells:
        match = re.search(r"(\d+)\s*(?:-|~|to)?\s*(\d+)?\s*S\b", cells[0][1], re.IGNORECASE)
        if match:
            low = int(match.group(1))
            high = int(match.group(2) or low)
            performance["battery_series_cells_min"] = min(low, high)
            performance["battery_series_cells_max"] = max(low, high)
            source_fields[cells[0][0]] = cells[0][1]

    model_values = [value for label, value in pairs if "model no" in _normal(label)]
    part_number = title
    if len(set(model_values)) == 1 and len(model_values[0]) <= 80:
        part_number = model_values[0]
    if not re.search(r"[A-Za-z0-9]", part_number):
        return None

    return SourceRecord(
        id=f"{kind}_tmotor_{_slug(part_number)}",
        kind=kind,
        manufacturer="T-MOTOR",
        part_number=part_number,
        source_url=url,
        source_sha256=_sha256(payload),
        mass_kg=round(mass, 8),
        bounding_box_m=bounds,
        frame=frame,
        performance=performance,
        interface_parameters=interface,
        source_fields=dict(sorted(source_fields.items())),
        geometry_note=geometry_note,
        geometry_estimated=estimated,
    )


def _molicel_record(url: str, payload: bytes) -> SourceRecord | None:
    page = payload.decode("utf-8", errors="replace")
    title = _heading(page)
    model_match = re.search(r"INR[- ]?\d{5}[- ]?[A-Z0-9]+", title, re.IGNORECASE)
    if not model_match:
        return None
    part_number = model_match.group(0).upper().replace(" ", "-")
    pairs = _dt_dd_pairs(page)
    fields = {_normal(label): (label, value) for label, value in pairs}

    required = (
        "nominal voltage",
        "typical capacity",
        "discharge current",
        "diameter max",
        "height max",
        "weight max",
    )
    if any(key not in fields for key in required):
        return None
    voltage = _first_number(fields["nominal voltage"][1])
    capacity = _first_number(fields["typical capacity"][1])
    discharge = _first_number(fields["discharge current"][1])
    diameter_mm = _first_number(fields["diameter max"][1])
    height_mm = _first_number(fields["height max"][1])
    mass = _mass_kg(fields["weight max"][1])
    if None in (voltage, capacity, discharge, diameter_mm, height_mm, mass):
        return None
    assert voltage is not None and capacity is not None and discharge is not None
    assert diameter_mm is not None and height_mm is not None and mass is not None

    performance: dict[str, Any] = {
        "nominal_voltage_v": voltage,
        "typical_capacity_ah": capacity,
        "published_discharge_current_a": discharge,
        "nominal_energy_wh": round(voltage * capacity, 6),
    }
    for key, target in (
        ("charge current", "published_charge_current_a"),
        ("energy density volumetric", "volumetric_energy_density_wh_per_l"),
        ("energy density gravimetric", "gravimetric_energy_density_wh_per_kg"),
    ):
        if key in fields and (number := _first_number(fields[key][1])) is not None:
            performance[target] = number

    source_fields = {fields[key][0]: fields[key][1] for key in required}
    for key in ("charge current", "energy density volumetric", "energy density gravimetric"):
        if key in fields:
            source_fields[fields[key][0]] = fields[key][1]

    return SourceRecord(
        id=f"battery_cell_molicel_{_slug(part_number)}",
        kind="battery_cell",
        manufacturer="Molicel",
        part_number=part_number,
        source_url=url,
        source_sha256=_sha256(payload),
        mass_kg=round(mass, 8),
        bounding_box_m=(
            round(diameter_mm / 1000.0, 8),
            round(diameter_mm / 1000.0, 8),
            round(height_mm / 1000.0, 8),
        ),
        frame="cell_axis",
        performance=performance,
        interface_parameters={"nominal_voltage_v": voltage},
        source_fields=dict(sorted(source_fields.items())),
        geometry_note="published maximum cylindrical diameter and height",
    )


def _tattu_record(url: str, payload: bytes) -> SourceRecord | None:
    page = payload.decode("utf-8", errors="replace")
    pairs = _table_pairs(page)
    fields = {_normal(label.rstrip(":")): (label.rstrip(":"), value) for label, value in pairs}

    sku_match = re.search(r'"sku"\s*:\s*"([A-Za-z0-9._+-]+)"', page)
    part_number = sku_match.group(1) if sku_match else ""
    if "sku" in fields and re.fullmatch(r"[A-Za-z0-9._+-]+", fields["sku"][1]):
        part_number = fields["sku"][1]
    if not part_number:
        return None

    required = (
        "capacity mah",
        "configuration",
        "connector type",
        "length 5mm",
        "width 2mm",
        "height 2mm",
        "net weight 20g",
        "voltage v",
        "discharge rate c",
    )
    if any(key not in fields for key in required):
        return None
    capacity_mah = _first_number(fields["capacity mah"][1])
    voltage = _first_number(fields["voltage v"][1])
    discharge_c = _first_number(fields["discharge rate c"][1])
    length_mm = _first_number(fields["length 5mm"][1])
    width_mm = _first_number(fields["width 2mm"][1])
    height_mm = _first_number(fields["height 2mm"][1])
    mass = _mass_from_field(fields["net weight 20g"][0], fields["net weight 20g"][1])
    if None in (capacity_mah, voltage, discharge_c, length_mm, width_mm, height_mm, mass):
        return None
    assert capacity_mah is not None and voltage is not None and discharge_c is not None
    assert length_mm is not None and width_mm is not None and height_mm is not None
    assert mass is not None
    configuration = fields["configuration"][1]
    cell_match = re.search(r"(\d+)S(?:\d+P)?", configuration, re.IGNORECASE)
    if cell_match is None:
        return None
    series_cells = int(cell_match.group(1))
    connector = fields["connector type"][1]
    performance = {
        "nominal_voltage_v": voltage,
        "capacity_ah": round(capacity_mah / 1000.0, 6),
        "nominal_energy_wh": round(voltage * capacity_mah / 1000.0, 6),
        "series_cells": series_cells,
        "published_discharge_rate_c": discharge_c,
    }
    burst = fields.get("max burst discharge rate c")
    if burst and (burst_c := _first_number(burst[1])) is not None:
        performance["published_burst_discharge_rate_c"] = burst_c
    source_fields = {fields[key][0]: fields[key][1] for key in required}
    if burst:
        source_fields[burst[0]] = burst[1]
    return SourceRecord(
        id=f"battery_pack_tattu_{_slug(part_number)}",
        kind="battery_pack",
        manufacturer="Tattu",
        part_number=part_number,
        source_url=url,
        source_sha256=_sha256(payload),
        mass_kg=round(mass, 8),
        bounding_box_m=(
            round(length_mm / 1000.0, 8),
            round(width_mm / 1000.0, 8),
            round(height_mm / 1000.0, 8),
        ),
        frame="pack_origin",
        performance=performance,
        interface_parameters={
            "nominal_voltage_v": voltage,
            "connector": connector,
            "series_cells": series_cells,
        },
        source_fields=dict(sorted(source_fields.items())),
        geometry_note="published pack length, width, height, and net weight",
    )


def _discover_urls(index_url: str, pattern: re.Pattern[str]) -> set[str]:
    page = _fetch(index_url).decode("utf-8", errors="replace")
    return {html.unescape(item) for item in pattern.findall(page)}


def refresh_snapshot(path: Path) -> list[SourceRecord]:
    url_kinds: dict[str, str] = {}
    for kind, category_urls in TMOTOR_CATEGORY_URLS.items():
        for category_url in category_urls:
            for url in _discover_urls(category_url, PRODUCT_URL_RE):
                url_kinds.setdefault(url, kind)

    molicel_urls: set[str] = set(MOLICEL_SEED_URLS)
    for index_url in MOLICEL_INDEX_URLS:
        molicel_urls.update(_discover_urls(index_url, MOLICEL_URL_RE))

    tattu_counts: Counter[str] = Counter()
    reached = 0
    for category_url in TATTU_CATEGORY_URLS:
        try:
            tattu_index = _fetch(category_url).decode("utf-8", errors="replace")
        except Exception:
            # One dead category must not cost the whole catalogue; a missing
            # page is fewer packs, not a failed generation.
            continue
        product_grid = re.search(
            r'<form\b[^>]*class="product-collection"[^>]*>.*?</form>',
            tattu_index,
            re.IGNORECASE | re.DOTALL,
        )
        if product_grid is None:
            continue
        reached += 1
        tattu_counts.update(
            html.unescape(item) for item in TATTU_URL_RE.findall(product_grid.group(0))
        )
    if not reached:
        raise GenerationError("no Tattu category page returned a product grid")
    tattu_urls = {
        url
        for url, count in tattu_counts.items()
        if count >= 2
        and not any(term in url for term in ("login.php", "cart.php", "compare", "wishlist"))
    }

    fetched: dict[str, bytes] = {}
    urls = sorted(set(url_kinds) | molicel_urls | tattu_urls)
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(_fetch, url): url for url in urls}
        for future in as_completed(futures):
            url = futures[future]
            try:
                fetched[url] = future.result()
            except Exception as exc:
                raise GenerationError(f"failed to fetch {url}: {exc}") from exc

    records: list[SourceRecord] = []
    for url in sorted(url_kinds):
        record = _tmotor_record(url_kinds[url], url, fetched[url])
        if record is not None:
            records.append(record)
    for url in sorted(molicel_urls):
        record = _molicel_record(url, fetched[url])
        if record is not None:
            records.append(record)
    for url in sorted(tattu_urls):
        record = _tattu_record(url, fetched[url])
        if record is not None:
            records.append(record)

    by_id: dict[str, SourceRecord] = {}
    for record in records:
        previous = by_id.get(record.id)
        if previous is not None and previous != record:
            raise GenerationError(f"conflicting records share id {record.id}")
        by_id[record.id] = record
    records = [by_id[key] for key in sorted(by_id)]

    counts = {
        kind: sum(item.kind == kind for item in records)
        for kind in (
            "battery_cell",
            "battery_pack",
            "brushless_motor",
            "electronic_speed_controller",
            "propeller",
        )
    }
    minimums = {
        "battery_cell": 8,
        "battery_pack": 5,
        "brushless_motor": 12,
        "electronic_speed_controller": 2,
        "propeller": 8,
    }
    short = {
        kind: (counts[kind], minimum)
        for kind, minimum in minimums.items()
        if counts[kind] < minimum
    }
    if short:
        raise GenerationError(f"manufacturer extraction produced too few records: {short}")

    content = b"".join(
        json.dumps(asdict(record), sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n"
        for record in records
    )
    _atomic_write(path, content)
    return records


def load_snapshot(path: Path) -> list[SourceRecord]:
    records: list[SourceRecord] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
            payload["bounding_box_m"] = tuple(payload["bounding_box_m"])
            record = SourceRecord(**payload)
            if record.kind == "brushless_motor":
                performance = dict(record.performance)
                corrected_kv = _kv_rpm_per_v(record.source_fields.items(), record.part_number)
                if corrected_kv is not None:
                    performance["kv_rpm_per_v"] = corrected_kv
                elif (
                    "kv_rpm_per_v" in performance
                    and not 50.0 <= float(performance["kv_rpm_per_v"]) <= 10000.0
                ):
                    performance.pop("kv_rpm_per_v")
                record = replace(record, performance=dict(sorted(performance.items())))
            records.append(record)
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise GenerationError(f"invalid snapshot line {line_number}: {exc}") from exc
    if not records:
        raise GenerationError("aerial source snapshot is empty")
    ids = [record.id for record in records]
    if len(ids) != len(set(ids)):
        raise GenerationError("aerial source snapshot contains duplicate ids")
    return sorted(records, key=lambda item: item.id)


def _snapshot_content(records: Iterable[SourceRecord]) -> bytes:
    return b"".join(
        json.dumps(asdict(record), sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n"
        for record in records
    )


def _interfaces(record: SourceRecord) -> list[dict[str, Any]]:
    if record.kind == "battery_cell":
        parameters = dict(record.interface_parameters)
        return [
            {"id": "positive", "type": "electrical.dc_cell_positive", "parameters": parameters},
            {"id": "negative", "type": "electrical.dc_cell_negative", "parameters": parameters},
        ]
    if record.kind == "brushless_motor":
        return [
            {"id": "shaft", "type": "mechanical.rotor_shaft", "parameters": {}},
            {"id": "phases", "type": "electrical.three_phase_motor", "parameters": {}},
            {"id": "mount", "type": "mechanical.motor_mount", "parameters": {}},
        ]
    if record.kind == "battery_pack":
        return [
            {
                "id": "power",
                "type": "electrical.dc_battery_pack",
                "parameters": dict(record.interface_parameters),
            }
        ]
    if record.kind == "electronic_speed_controller":
        return [
            {"id": "dc_in", "type": "electrical.dc_power_input", "parameters": {}},
            {"id": "motor_out", "type": "electrical.three_phase_motor", "parameters": {}},
            {"id": "control", "type": "signal.motor_control", "parameters": {}},
        ]
    if record.kind == "propeller":
        return [
            {
                "id": "hub",
                "type": "mechanical.propeller_hub",
                "parameters": dict(record.interface_parameters),
            }
        ]
    raise GenerationError(f"unsupported aerial component kind {record.kind}")


def _component(record: SourceRecord, snapshot_hash: str) -> dict[str, Any]:
    uncertainty_notes = [
        "No CAD model or measured inertia is attached; rigid-body mass distribution is estimated.",
    ]
    if record.geometry_estimated:
        uncertainty_notes.append(record.geometry_note)
    return {
        "schema_version": "1.0",
        "id": record.id,
        "kind": record.kind,
        "manufacturer": record.manufacturer,
        "part_number": record.part_number,
        "source_urls": [record.source_url],
        "status": "real_component",
        "geometry": {
            "cad_file": None,
            "mass_kg": record.mass_kg,
            "frame": record.frame,
            "bounding_box_m": list(record.bounding_box_m),
        },
        "interfaces": _interfaces(record),
        "performance": record.performance,
        "models": {
            "cad": "missing",
            "rigid_body": "estimated",
            "electrical": "published_parameters_only",
        },
        "uncertainty": {
            "geometry_estimated": record.geometry_estimated,
            "notes": " ".join(uncertainty_notes),
            "unresolved": [
                "Performance is not independently measured by Franklin.",
                "Thermal and dynamic response models are not yet attached.",
            ],
        },
        "provenance": {
            "record_source": (
                f"official manufacturer product page; {GENERATOR_MARKER}; "
                f"page SHA-256 {record.source_sha256}; snapshot SHA-256 {snapshot_hash}"
            ),
            "geometry_source": record.geometry_note,
            "physical_validation": False,
            "retrieved_on": RETRIEVED_ON,
            "content_hash": record.source_sha256,
        },
    }


def build_outputs(records: Iterable[SourceRecord], snapshot_hash: str) -> dict[str, bytes]:
    outputs: dict[str, bytes] = {}
    for record in records:
        filename = (
            f"{GENERATED_PREFIX}{record.kind}_{_slug(record.manufacturer)}_"
            f"{_slug(record.part_number)}.json"
        )
        if filename in outputs:
            raise GenerationError(f"generated filename collision: {filename}")
        outputs[filename] = (
            json.dumps(_component(record, snapshot_hash), indent=2, ensure_ascii=False).encode(
                "utf-8"
            )
            + b"\n"
        )
    return dict(sorted(outputs.items()))


def _manifest_payload(catalogue_dir: Path, generated_names: Iterable[str]) -> dict[str, Any]:
    path = catalogue_dir / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    records = manifest.get("component_records")
    if not isinstance(records, list):
        raise GenerationError("manifest component_records is not a list")
    own = {f"components/catalogue/{name}" for name in generated_names}
    retained = [
        str(item) for item in records if not Path(str(item)).name.startswith(GENERATED_PREFIX)
    ]
    manual = [item for item in retained if "_generated_" not in Path(item).name]
    other_generated = [item for item in retained if "_generated_" in Path(item).name]
    manifest["component_records"] = manual + sorted(set(other_generated) | own)
    summary = manifest.setdefault("grounding_summary", {})
    summary["real_component_count"] = len(manifest["component_records"])
    return manifest


def _hash_manifest(outputs: dict[str, bytes], snapshot_hash: str) -> bytes:
    lines = [
        f"# snapshot_sha256 {snapshot_hash}",
        f"# snapshot {SNAPSHOT_NAME}",
        f"# generator {GENERATOR_ID}",
    ]
    lines.extend(f"{_sha256(content)}  {filename}" for filename, content in outputs.items())
    return ("\n".join(lines) + "\n").encode("utf-8")


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


def write_outputs(catalogue_dir: Path, outputs: dict[str, bytes], snapshot_hash: str) -> None:
    expected = {catalogue_dir / name for name in outputs}
    for stale in catalogue_dir.glob(f"{GENERATED_PREFIX}*.json"):
        if stale in expected:
            continue
        payload = json.loads(stale.read_text(encoding="utf-8"))
        source = str(payload.get("provenance", {}).get("record_source", ""))
        if GENERATOR_MARKER not in source:
            raise GenerationError(f"refusing to remove non-generator-owned file {stale}")
        stale.unlink()
    for filename, content in outputs.items():
        _atomic_write(catalogue_dir / filename, content)
    _atomic_write(catalogue_dir / HASH_MANIFEST_NAME, _hash_manifest(outputs, snapshot_hash))
    manifest = _manifest_payload(catalogue_dir, outputs)
    _atomic_write(
        catalogue_dir / "manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8") + b"\n",
    )


def check_outputs(catalogue_dir: Path, outputs: dict[str, bytes], snapshot_hash: str) -> None:
    mismatches: list[str] = []
    expected_names = set(outputs)
    actual_names = {path.name for path in catalogue_dir.glob(f"{GENERATED_PREFIX}*.json")}
    mismatches.extend(f"missing {name}" for name in sorted(expected_names - actual_names))
    mismatches.extend(f"unexpected {name}" for name in sorted(actual_names - expected_names))
    for filename, expected in outputs.items():
        path = catalogue_dir / filename
        if path.exists() and path.read_bytes() != expected:
            mismatches.append(f"content differs: {filename}")
    hashes = catalogue_dir / HASH_MANIFEST_NAME
    if not hashes.exists() or hashes.read_bytes() != _hash_manifest(outputs, snapshot_hash):
        mismatches.append(HASH_MANIFEST_NAME)
    expected_manifest = _manifest_payload(catalogue_dir, outputs)
    actual_manifest = json.loads((catalogue_dir / "manifest.json").read_text(encoding="utf-8"))
    if actual_manifest != expected_manifest:
        mismatches.append("manifest.json")
    if mismatches:
        raise GenerationError("aerial catalogue check failed: " + ", ".join(mismatches))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--refresh", action="store_true", help="fetch manufacturer pages and replace snapshot"
    )
    action.add_argument(
        "--write", action="store_true", help="generate records from the local snapshot"
    )
    action.add_argument(
        "--check", action="store_true", help="check records against the local snapshot"
    )
    parser.add_argument("--catalogue-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    catalogue_dir = args.catalogue_dir.resolve()
    snapshot_path = catalogue_dir / SNAPSHOT_NAME

    if args.refresh:
        records = refresh_snapshot(snapshot_path)
        counts = {
            kind: sum(record.kind == kind for record in records)
            for kind in sorted({r.kind for r in records})
        }
        print(f"refreshed {len(records)} official aerial source records: {counts}")
        return 0

    records = load_snapshot(snapshot_path)
    snapshot_bytes = snapshot_path.read_bytes()
    canonical_snapshot = _snapshot_content(records)
    if canonical_snapshot != snapshot_bytes:
        if args.write:
            _atomic_write(snapshot_path, canonical_snapshot)
            snapshot_bytes = canonical_snapshot
        else:
            raise GenerationError("aerial source snapshot is not canonical; run --write")
    snapshot_hash = _sha256(snapshot_bytes)
    outputs = build_outputs(records, snapshot_hash)
    if args.write:
        write_outputs(catalogue_dir, outputs, snapshot_hash)
        verb = "wrote"
    else:
        check_outputs(catalogue_dir, outputs, snapshot_hash)
        verb = "checked"
    counts = {
        kind: sum(record.kind == kind for record in records)
        for kind in sorted({r.kind for r in records})
    }
    print(f"{verb} {len(outputs)} grounded aerial records: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
