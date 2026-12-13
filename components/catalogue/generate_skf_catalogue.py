#!/usr/bin/env python3
"""Generate grounded SKF bearing records from a pinned manufacturer PDF.

The generator deliberately parses only facts that the catalogue prints twice:
metric and imperial boundary dimensions, plus kg/lb mass.  A row is rejected
unless those redundant columns agree.  Product designations are read from the
table; they are never synthesized from a bearing-series rule.

Usage::

    python components/catalogue/generate_skf_catalogue.py \
        --source-pdf /path/to/skf-catalogue.pdf --write

    python components/catalogue/generate_skf_catalogue.py \
        --source-pdf /path/to/skf-catalogue.pdf --check

The source document is hash-pinned.  A revised manufacturer catalogue must be
reviewed and deliberately re-pinned before it can change committed records.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


SOURCE_URL = (
    "https://cdn.skfmediahub.skf.com/api/public/0901d196807026e8/"
    "pdf_preview_medium/0901d196807026e8_pdf_preview_medium.pdf"
)
SOURCE_SHA256 = "8a84e00562266c6578433a2be6c0674a37f4d2a8907b3176dce2bd0848211ace"
RETRIEVED_ON = "2026-07-28"
MAX_OUTSIDE_DIAMETER_MM = 250.0
GENERATED_PREFIX = "skf_generated_"
HASH_MANIFEST_NAME = "skf_generated_hashes.sha256"
GENERATOR_ID = "components/catalogue/generate_skf_catalogue.py"
GENERATOR_MARKER = f"generated deterministically by {GENERATOR_ID}"

# PDF page numbers are one-based and refer to the pinned PDF, not the page
# number printed in the catalogue footer.
EXPECTED_COUNTS = {
    "deep_groove": 246,
    "angular_contact": 71,
    "tapered_roller": 242,
}

ROW_RE = re.compile(
    r"^\s*(?P<designation>.+?)\s+"
    r"(?P<bore_mm>\d+(?:\.\d+)?)\s+"
    r"(?P<bore_in>\d+\.\d{4})\s+"
    r"(?P<outer_mm>\d+(?:\.\d+)?)\s+"
    r"(?P<outer_in>\d+\.\d{4})\s+"
    r"(?P<width_mm>\d+(?:\.\d+)?)\s+"
    r"(?P<width_in>\d+\.\d{4})\s+"
    r"(?P<rest>.+?)\s*$"
)
DESIGNATION_RE = re.compile(r"[A-Z0-9 /.-]+")


@dataclass(frozen=True)
class Family:
    key: str
    kind: str
    pages: tuple[int, ...]
    mass_columns_from_end: int
    record_source: str


@dataclass(frozen=True)
class ProductRow:
    family: Family
    designation: str
    bore_mm: float
    outer_mm: float
    width_mm: float
    mass_kg: float
    pdf_page: int


FAMILIES = (
    Family(
        key="deep_groove",
        kind="ball_bearing",
        pages=tuple(range(42, 58)),
        mass_columns_from_end=2,
        record_source="SKF deep-groove ball-bearing product tables",
    ),
    Family(
        key="angular_contact",
        kind="angular_contact_bearing",
        pages=tuple(range(70, 76)),
        mass_columns_from_end=2,
        record_source="SKF single-row angular-contact ball-bearing product tables",
    ),
    Family(
        key="tapered_roller",
        kind="tapered_roller_bearing",
        pages=tuple(range(234, 244)),
        mass_columns_from_end=4,
        record_source="SKF single-row tapered-roller-bearing product tables",
    ),
)


class GenerationError(RuntimeError):
    """The pinned source or a parsed row failed a deterministic check."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_designation(raw: str) -> str:
    value = " ".join(raw.split())
    # pdftotext occasionally separates digits in a numeric designation, e.g.
    # ``30 2 / 28``.  Letters remain separated, so ``7200 BE`` is preserved.
    value = re.sub(r"(?<=\d)\s+(?=\d)", "", value)
    value = re.sub(r"\s*/\s*", "/", value)
    if not value or DESIGNATION_RE.fullmatch(value) is None:
        raise GenerationError(f"unsafe or empty designation extracted: {raw!r}")
    return value


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    if not slug:
        raise GenerationError(f"designation has no filename-safe content: {value!r}")
    return slug


def _close_metric_to_inch(metric_mm: float, imperial_in: float) -> bool:
    # Four-decimal inch columns round to about 0.00127 mm. Some half-tenth-mm
    # dimensions differ by 0.0002 in after catalogue rounding.
    return abs(metric_mm / 25.4 - imperial_in) <= 0.00021


def _close_kg_to_lb(mass_kg: float, mass_lb: float) -> bool:
    # Small catalogue masses are displayed at only 0.1 lb precision.
    return abs(mass_kg * 2.20462 - mass_lb) <= max(0.15, 0.04 * mass_lb)


def _extract_pages(source_pdf: Path) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="franklin-skf-") as temp_dir:
        text_path = Path(temp_dir) / "catalogue.txt"
        try:
            subprocess.run(
                ["pdftotext", "-layout", str(source_pdf), str(text_path)],
                check=True,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise GenerationError("pdftotext is required to parse the source PDF") from exc
        except subprocess.CalledProcessError as exc:
            raise GenerationError(f"pdftotext failed: {exc.stderr.strip()}") from exc
        return text_path.read_text(encoding="utf-8", errors="replace").split("\f")


def _parse_family(pages: list[str], family: Family) -> list[ProductRow]:
    by_designation: dict[str, ProductRow] = {}
    for page_number in family.pages:
        try:
            page = pages[page_number - 1]
        except IndexError as exc:
            raise GenerationError(
                f"source has no PDF page {page_number} required by {family.key}"
            ) from exc

        for line in page.splitlines():
            match = ROW_RE.match(line)
            if match is None:
                continue

            bore_mm = float(match["bore_mm"])
            bore_in = float(match["bore_in"])
            outer_mm = float(match["outer_mm"])
            outer_in = float(match["outer_in"])
            width_mm = float(match["width_mm"])
            width_in = float(match["width_in"])
            trailing = match["rest"].split()
            try:
                mass_kg = float(trailing[-family.mass_columns_from_end])
                mass_lb = float(trailing[-family.mass_columns_from_end + 1])
            except (IndexError, ValueError):
                continue

            # These filters distinguish product rows from headings, examples,
            # and tables outside the supported nominal envelope.
            if not (0.0 < bore_mm < outer_mm <= MAX_OUTSIDE_DIAMETER_MM):
                continue
            if not (0.0 < width_mm < outer_mm and mass_kg > 0.0):
                continue
            if not all(
                (
                    _close_metric_to_inch(bore_mm, bore_in),
                    _close_metric_to_inch(outer_mm, outer_in),
                    _close_metric_to_inch(width_mm, width_in),
                    _close_kg_to_lb(mass_kg, mass_lb),
                )
            ):
                continue

            designation = _canonical_designation(match["designation"])
            row = ProductRow(
                family=family,
                designation=designation,
                bore_mm=bore_mm,
                outer_mm=outer_mm,
                width_mm=width_mm,
                mass_kg=mass_kg,
                pdf_page=page_number,
            )
            previous = by_designation.get(designation)
            if previous is not None and previous != row:
                raise GenerationError(
                    f"conflicting rows for {family.key} {designation}: "
                    f"{previous} vs {row}"
                )
            by_designation[designation] = row

    rows = [by_designation[key] for key in sorted(by_designation)]
    expected = EXPECTED_COUNTS[family.key]
    if len(rows) != expected:
        raise GenerationError(
            f"{family.key}: parsed {len(rows)} records, expected {expected}; "
            "the source or extraction layout changed"
        )
    return rows


def parse_source(source_pdf: Path) -> list[ProductRow]:
    source_bytes = source_pdf.read_bytes()
    actual_hash = sha256_bytes(source_bytes)
    if actual_hash != SOURCE_SHA256:
        raise GenerationError(
            f"source SHA-256 is {actual_hash}, expected {SOURCE_SHA256}; "
            "review and re-pin the manufacturer document before generation"
        )
    pages = _extract_pages(source_pdf)
    rows = [row for family in FAMILIES for row in _parse_family(pages, family)]
    expected_total = sum(EXPECTED_COUNTS.values())
    if len(rows) != expected_total:
        raise GenerationError(f"parsed {len(rows)} total records, expected {expected_total}")
    return rows


def _metres(value_mm: float) -> float:
    return round(value_mm / 1000.0, 8)


def _record(row: ProductRow) -> dict[str, Any]:
    family = row.family
    slug = _slug(row.designation)
    return {
        "schema_version": "1.0",
        "id": f"{family.kind}_skf_{slug}",
        "kind": family.kind,
        "manufacturer": "SKF",
        "part_number": row.designation,
        "source_urls": [SOURCE_URL],
        "status": "real_component",
        "geometry": {
            "cad_file": None,
            "mass_kg": row.mass_kg,
            "frame": "component_origin",
            "bounding_box_m": [
                _metres(row.outer_mm),
                _metres(row.outer_mm),
                _metres(row.width_mm),
            ],
        },
        "interfaces": [
            {
                "id": "bore",
                "type": "mechanical.shaft_bore",
                "parameters": {"bore_diameter_m": _metres(row.bore_mm)},
            },
            {
                "id": "outer",
                "type": "mechanical.bearing_od",
                "parameters": {
                    "outer_diameter_m": _metres(row.outer_mm),
                    "width_m": _metres(row.width_mm),
                },
            },
        ],
        "models": {"cad": "simplified", "rigid_body": "estimated"},
        "uncertainty": {
            "mass_percent": 5,
            "notes": (
                "Published catalogue reference mass; internal geometry and mass "
                "distribution are not represented. Nominal boundary dimensions "
                "passed the source's metric/imperial cross-check."
            ),
        },
        "provenance": {
            "record_source": (
                f"{family.record_source}; {GENERATOR_MARKER}; "
                f"source document SHA-256 {SOURCE_SHA256}"
            ),
            "geometry_source": (
                f"manufacturer principal-dimensions table, PDF page {row.pdf_page}; "
                "source units mm/in and kg/lb cross-checked"
            ),
            "physical_validation": False,
            "retrieved_on": RETRIEVED_ON,
        },
    }


def build_outputs(rows: Iterable[ProductRow]) -> dict[str, bytes]:
    outputs: dict[str, bytes] = {}
    ids: set[str] = set()
    for row in rows:
        payload = _record(row)
        record_id = str(payload["id"])
        if record_id in ids:
            raise GenerationError(f"duplicate generated component id: {record_id}")
        ids.add(record_id)
        filename = f"{GENERATED_PREFIX}{row.family.key}_{_slug(row.designation)}.json"
        if filename in outputs:
            raise GenerationError(f"filename collision: {filename}")
        outputs[filename] = (
            json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
        )
    return dict(sorted(outputs.items()))


def _manifest_payload(catalogue_dir: Path, generated_names: list[str]) -> dict[str, Any]:
    manifest_path = catalogue_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = manifest.get("component_records")
    if not isinstance(records, list):
        raise GenerationError("manifest component_records is not a list")
    retained = [
        str(item)
        for item in records
        if not Path(str(item)).name.startswith(GENERATED_PREFIX)
    ]
    manual = [item for item in retained if "_generated_" not in Path(item).name]
    other_generated = [item for item in retained if "_generated_" in Path(item).name]
    generated = {f"components/catalogue/{name}" for name in generated_names}
    manifest["component_records"] = manual + sorted(set(other_generated) | generated)
    summary = manifest.setdefault("grounding_summary", {})
    summary["real_component_count"] = len(manifest["component_records"])
    return manifest


def _hash_manifest(outputs: dict[str, bytes]) -> bytes:
    header = [
        f"# source_sha256 {SOURCE_SHA256}",
        f"# source_url {SOURCE_URL}",
        f"# generator {GENERATOR_ID}",
    ]
    lines = header + [
        f"{sha256_bytes(content)}  {filename}"
        for filename, content in outputs.items()
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def write_outputs(catalogue_dir: Path, outputs: dict[str, bytes]) -> None:
    expected_paths = {catalogue_dir / name for name in outputs}
    for stale in catalogue_dir.glob(f"{GENERATED_PREFIX}*.json"):
        if stale in expected_paths:
            continue
        try:
            payload = json.loads(stale.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GenerationError(f"refusing to remove unreadable generated file {stale}") from exc
        record_source = str(payload.get("provenance", {}).get("record_source", ""))
        if GENERATOR_MARKER not in record_source:
            raise GenerationError(f"refusing to remove non-generator-owned file {stale}")
        stale.unlink()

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
    expected_names = set(outputs)
    actual_names = {path.name for path in catalogue_dir.glob(f"{GENERATED_PREFIX}*.json")}
    for missing in sorted(expected_names - actual_names):
        mismatches.append(f"missing {missing}")
    for extra in sorted(actual_names - expected_names):
        mismatches.append(f"unexpected {extra}")
    for filename, expected in outputs.items():
        path = catalogue_dir / filename
        if path.exists() and path.read_bytes() != expected:
            mismatches.append(f"content differs: {filename}")

    expected_hashes = _hash_manifest(outputs)
    hash_path = catalogue_dir / HASH_MANIFEST_NAME
    if not hash_path.exists() or hash_path.read_bytes() != expected_hashes:
        mismatches.append(HASH_MANIFEST_NAME)

    expected_manifest = _manifest_payload(catalogue_dir, list(outputs))
    actual_manifest = json.loads((catalogue_dir / "manifest.json").read_text(encoding="utf-8"))
    if actual_manifest != expected_manifest:
        mismatches.append("manifest.json")

    if mismatches:
        raise GenerationError("generated catalogue check failed: " + ", ".join(mismatches))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-pdf", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true")
    action.add_argument("--check", action="store_true")
    parser.add_argument(
        "--catalogue-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
    )
    args = parser.parse_args()

    rows = parse_source(args.source_pdf.resolve())
    outputs = build_outputs(rows)
    if args.write:
        write_outputs(args.catalogue_dir.resolve(), outputs)
        verb = "wrote"
    else:
        check_outputs(args.catalogue_dir.resolve(), outputs)
        verb = "checked"
    counts = {
        family.key: sum(1 for row in rows if row.family == family)
        for family in FAMILIES
    }
    print(f"{verb} {len(outputs)} verified SKF records: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
