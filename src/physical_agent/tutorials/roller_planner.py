"""Franklin Learn generalized assembly & repair planner (roller-between-cheeks fixture).

Implements:
- Roller-between-cheeks fixture (two cheeks, axle, two spacers, roller, removable cover).
- Deterministic obstruction detection (e.g. cover blocking tool/part access).
- Automatic sequence replanning + reverse-removal (serviceability) verification.
- Part-ID-coupled stale-view build gate (fails build if an obsolete view survives
  after changing a part such as a spacer).
- Reviewer-minutes and correction-time tracking against manual baseline.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Literal

from pydantic import BaseModel, Field


class FixturePart(BaseModel):
    part_id: str
    role: str
    dimensions_mm: dict[str, float]
    requires_installed: list[str] = Field(default_factory=list)
    blocked_if_installed: list[str] = Field(default_factory=list)
    tool_clearance_mm: float = 0.0

    @property
    def part_sha256(self) -> str:
        payload = json.dumps(
            {
                "part_id": self.part_id,
                "role": self.role,
                "dimensions_mm": self.dimensions_mm,
                "tool_clearance_mm": self.tool_clearance_mm,
            },
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()[:16]


class AssemblyFixture(BaseModel):
    fixture_id: str
    title: str
    parts: list[FixturePart]

    def part_map(self) -> dict[str, FixturePart]:
        return {p.part_id: p for p in self.parts}

    def part_hashes(self) -> dict[str, str]:
        return {p.part_id: p.part_sha256 for p in self.parts}


class ObstructionFinding(BaseModel):
    step_index: int
    part_id: str
    blocking_part_id: str
    kind: Literal["blocked_access", "missing_prerequisite"]
    message: str


class SequenceCheckReport(BaseModel):
    fixture_id: str
    sequence: list[str]
    valid: bool
    obstructions: list[ObstructionFinding]
    reverse_removal_valid: bool
    trapped_parts_on_reverse: list[str]
    physical_validation: bool = False


class GeneratedViewSpec(BaseModel):
    view_id: str
    step_index: int
    part_id: str
    caption: str
    inspection_prompt: str
    part_hashes: dict[str, str]


class InstructionBuildReport(BaseModel):
    fixture_id: str
    build_ok: bool
    stale_view_ids: list[str]
    changed_part_ids: list[str]
    steps: list[str]
    views: list[GeneratedViewSpec]
    physical_validation: bool = False


class ReviewEffortRecord(BaseModel):
    guide_id: str
    manual_baseline_minutes: float = Field(gt=0)
    reviewer_minutes: float = Field(ge=0)
    skipped_steps: int = Field(default=0, ge=0)
    manual_corrections: int = Field(default=0, ge=0)

    @property
    def exceeds_manual_baseline(self) -> bool:
        return self.reviewer_minutes > self.manual_baseline_minutes


def roller_between_cheeks_fixture(*, spacer_thickness_mm: float = 4.0) -> AssemblyFixture:
    """Standard roller-between-cheeks fixture from DMSI-Implementation.md."""
    return AssemblyFixture(
        fixture_id="roller-cheeks-v1",
        title="Roller between two cheeks with axle, spacers and removable cover",
        parts=[
            FixturePart(
                part_id="cheek_left",
                role="frame_cheek",
                dimensions_mm={"length": 90.0, "height": 50.0, "thickness": 6.0},
            ),
            FixturePart(
                part_id="cheek_right",
                role="frame_cheek",
                dimensions_mm={"length": 90.0, "height": 50.0, "thickness": 6.0},
                requires_installed=["cheek_left"],
            ),
            FixturePart(
                part_id="spacer_left",
                role="spacer",
                dimensions_mm={"od": 16.0, "id": 8.2, "thickness": spacer_thickness_mm},
                requires_installed=["cheek_left", "cheek_right"],
                blocked_if_installed=["removable_cover", "axle"],
            ),
            FixturePart(
                part_id="spacer_right",
                role="spacer",
                dimensions_mm={"od": 16.0, "id": 8.2, "thickness": spacer_thickness_mm},
                requires_installed=["cheek_left", "cheek_right"],
                blocked_if_installed=["removable_cover", "axle"],
            ),
            FixturePart(
                part_id="roller",
                role="rotating_roller",
                dimensions_mm={"od": 34.0, "id": 8.2, "width": 28.0},
                requires_installed=["spacer_left", "spacer_right"],
                blocked_if_installed=["removable_cover", "axle"],
            ),
            FixturePart(
                part_id="axle",
                role="shaft",
                dimensions_mm={"diameter": 8.0, "length": 54.0},
                requires_installed=["roller"],
                blocked_if_installed=["removable_cover"],
                tool_clearance_mm=22.0,
            ),
            FixturePart(
                part_id="removable_cover",
                role="service_cover",
                dimensions_mm={"length": 90.0, "width": 44.0, "thickness": 3.0},
                requires_installed=["cheek_left", "cheek_right"],
                tool_clearance_mm=15.0,
            ),
        ],
    )


def valid_roller_sequence() -> list[str]:
    return [
        "cheek_left",
        "cheek_right",
        "spacer_left",
        "spacer_right",
        "roller",
        "axle",
        "removable_cover",
    ]


def blocked_cover_roller_sequence() -> list[str]:
    """Known-failure fixture: cover installed before roller and axle."""
    return [
        "cheek_left",
        "cheek_right",
        "removable_cover",
        "spacer_left",
        "spacer_right",
        "roller",
        "axle",
    ]


def check_assembly_sequence(fixture: AssemblyFixture, sequence: list[str]) -> SequenceCheckReport:
    """Validate forward assembly order and reverse removal (serviceability)."""
    pmap = fixture.part_map()
    installed: set[str] = set()
    obstructions: list[ObstructionFinding] = []

    for idx, pid in enumerate(sequence):
        part = pmap[pid]
        for req in part.requires_installed:
            if req not in installed:
                obstructions.append(
                    ObstructionFinding(
                        step_index=idx,
                        part_id=pid,
                        blocking_part_id=req,
                        kind="missing_prerequisite",
                        message=f"Step {idx + 1} ({pid}) requires '{req}' to be installed first.",
                    )
                )
        for blk in part.blocked_if_installed:
            if blk in installed:
                obstructions.append(
                    ObstructionFinding(
                        step_index=idx,
                        part_id=pid,
                        blocking_part_id=blk,
                        kind="blocked_access",
                        message=(
                            f"Step {idx + 1} ({pid}) is obstructed by "
                            f"already-installed '{blk}'."
                        ),
                    )
                )
        installed.add(pid)

    # Reverse removal check: walk backwards; removing a part fails if any blocker is still present
    remaining = set(sequence)
    trapped: list[str] = []
    for pid in reversed(sequence):
        part = pmap[pid]
        still_blocking = [b for b in part.blocked_if_installed if b in remaining]
        if still_blocking:
            trapped.append(pid)
        remaining.discard(pid)

    return SequenceCheckReport(
        fixture_id=fixture.fixture_id,
        sequence=list(sequence),
        valid=(len(obstructions) == 0),
        obstructions=obstructions,
        reverse_removal_valid=(len(trapped) == 0),
        trapped_parts_on_reverse=trapped,
        physical_validation=False,
    )


def replan_obstructed_sequence(
    fixture: AssemblyFixture, sequence: list[str]
) -> tuple[list[str], SequenceCheckReport]:
    """Deterministically reorder an obstructed sequence so blockers come after blocked parts."""
    pmap = fixture.part_map()
    deps: dict[str, set[str]] = {pid: set() for pid in sequence}
    for pid in sequence:
        part = pmap[pid]
        for req in part.requires_installed:
            if req in deps:
                deps[pid].add(req)
        for blk in part.blocked_if_installed:
            if blk in deps:
                # Blocker must be installed AFTER pid
                deps[blk].add(pid)

    planned: list[str] = []
    remaining = list(sequence)
    while remaining:
        progressed = False
        for pid in list(remaining):
            if deps[pid].issubset(planned):
                planned.append(pid)
                remaining.remove(pid)
                progressed = True
                break
        if not progressed:
            # Cycle fallback: append remaining deterministically and let checker report failure
            planned.extend(remaining)
            break

    report = check_assembly_sequence(fixture, planned)
    return planned, report


def build_instruction_package(
    fixture: AssemblyFixture,
    sequence: list[str],
    *,
    existing_views: list[GeneratedViewSpec] | None = None,
) -> InstructionBuildReport:
    """Build part-ID-linked steps & 3D view specs; fail build if any existing view is stale."""
    current_hashes = fixture.part_hashes()
    pmap = fixture.part_map()

    stale_view_ids: list[str] = []
    changed_parts: set[str] = set()
    if existing_views:
        for view in existing_views:
            for pid, old_h in view.part_hashes.items():
                if current_hashes.get(pid) != old_h:
                    stale_view_ids.append(view.view_id)
                    changed_parts.add(pid)
                    break

    steps: list[str] = []
    views: list[GeneratedViewSpec] = []
    for idx, pid in enumerate(sequence):
        part = pmap[pid]
        steps.append(f"Step {idx + 1}: Install {part.part_id} ({part.role}).")
        views.append(
            GeneratedViewSpec(
                view_id=f"{fixture.fixture_id}-step-{idx + 1}-{part.part_id}",
                step_index=idx + 1,
                part_id=part.part_id,
                caption=(
                    f"Install {part.part_id} with {part.tool_clearance_mm:.1f} mm "
                    "tool clearance."
                ),
                inspection_prompt=(
                    f"Verify {part.part_id} seating and dimensions {part.dimensions_mm}."
                ),
                part_hashes={pid: current_hashes[pid]},
            )
        )

    return InstructionBuildReport(
        fixture_id=fixture.fixture_id,
        build_ok=(len(stale_view_ids) == 0),
        stale_view_ids=stale_view_ids,
        changed_part_ids=sorted(changed_parts),
        steps=steps,
        views=views,
        physical_validation=False,
    )


def export_roller_guide_package(
    out_dir: str | os.PathLike[str],
    fixture: AssemblyFixture,
    sequence: list[str],
    *,
    existing_views: list[GeneratedViewSpec] | None = None,
) -> dict[str, object]:
    """Export offline Markdown, HTML, and manifest.json for a roller sequence.

    Raises ValueError if the sequence has obstructions or if any existing view
    is stale after a geometry/spacer change.
    """
    from pathlib import Path

    seq_check = check_assembly_sequence(fixture, sequence)
    if not seq_check.valid or not seq_check.reverse_removal_valid:
        raise ValueError(f"Sequence failed assembly/service check: {seq_check.obstructions}")

    build = build_instruction_package(fixture, sequence, existing_views=existing_views)
    if not build.build_ok:
        raise ValueError(
            f"Stale views detected for changed parts {build.changed_part_ids}: "
            f"{build.stale_view_ids}"
        )

    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)

    md_lines = [
        f"# {fixture.title}",
        "",
        f"- Fixture ID: `{fixture.fixture_id}`",
        "- Physical validation: `false` (software sequence & view package)",
        "",
        "## Assembly Steps",
        "",
    ]
    for view in build.views:
        md_lines.append(f"### Step {view.step_index}: `{view.part_id}`")
        md_lines.append(f"- View ID: `{view.view_id}`")
        md_lines.append(f"- Caption: {view.caption}")
        md_lines.append(f"- Inspection: {view.inspection_prompt}")
        md_lines.append("")

    md_text = "\n".join(md_lines)
    (target / "guide.md").write_text(md_text, encoding="utf-8")

    html_items = "".join(
        f"<li><strong>Step {v.step_index} ({v.part_id})</strong>: {v.caption} "
        f"<em>{v.inspection_prompt}</em></li>"
        for v in build.views
    )
    html_text = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{fixture.title}</title></head><body>"
        f"<h1>{fixture.title}</h1>"
        "<p>Offline assembly &amp; service guide · physical_validation: false</p>"
        f"<ol>{html_items}</ol></body></html>\n"
    )
    (target / "guide.html").write_text(html_text, encoding="utf-8")

    manifest = {
        "fixture_id": fixture.fixture_id,
        "sequence": sequence,
        "part_hashes": fixture.part_hashes(),
        "views": [v.model_dump() for v in build.views],
        "physical_validation": False,
    }
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "out_dir": str(target),
        "files": ["guide.md", "guide.html", "manifest.json"],
        "step_count": len(build.views),
        "physical_validation": False,
    }
