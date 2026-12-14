from __future__ import annotations

import json

import pytest

from physical_agent.tutorials.roller_planner import (
    ReviewEffortRecord,
    blocked_cover_roller_sequence,
    build_instruction_package,
    check_assembly_sequence,
    export_roller_guide_package,
    replan_obstructed_sequence,
    roller_between_cheeks_fixture,
    valid_roller_sequence,
)


def test_blocked_cover_sequence_is_detected_and_replanned():
    fixture = roller_between_cheeks_fixture()
    bad_report = check_assembly_sequence(fixture, blocked_cover_roller_sequence())
    assert bad_report.valid is False
    assert bad_report.physical_validation is False
    assert any(
        o.blocking_part_id == "removable_cover" and o.kind == "blocked_access"
        for o in bad_report.obstructions
    )

    fixed_seq, fixed_report = replan_obstructed_sequence(fixture, blocked_cover_roller_sequence())
    assert fixed_report.valid is True
    assert fixed_report.reverse_removal_valid is True
    assert fixed_report.trapped_parts_on_reverse == []
    assert fixed_seq.index("removable_cover") > fixed_seq.index("roller")
    assert fixed_seq.index("removable_cover") > fixed_seq.index("axle")


def test_spacer_change_invalidates_stale_view_and_fails_build():
    fixture_v1 = roller_between_cheeks_fixture(spacer_thickness_mm=4.0)
    seq = valid_roller_sequence()
    build_v1 = build_instruction_package(fixture_v1, seq)
    assert build_v1.build_ok is True

    # Change spacer thickness -> existing views from v1 must fail the build gate
    fixture_v2 = roller_between_cheeks_fixture(spacer_thickness_mm=5.5)
    stale_check = build_instruction_package(fixture_v2, seq, existing_views=build_v1.views)
    assert stale_check.build_ok is False
    assert "spacer_left" in stale_check.changed_part_ids
    assert "spacer_right" in stale_check.changed_part_ids
    assert len(stale_check.stale_view_ids) == 2


def test_review_effort_flags_when_correction_exceeds_manual_baseline():
    good = ReviewEffortRecord(
        guide_id="roller-v1",
        manual_baseline_minutes=240.0,
        reviewer_minutes=90.0,
        manual_corrections=2,
    )
    assert good.exceeds_manual_baseline is False

    bad = ReviewEffortRecord(
        guide_id="roller-bad",
        manual_baseline_minutes=60.0,
        reviewer_minutes=75.0,
        manual_corrections=8,
    )
    assert bad.exceeds_manual_baseline is True


def test_roller_guide_package_export_and_stale_view_rejection(tmp_path):
    f1 = roller_between_cheeks_fixture(spacer_thickness_mm=4.0)
    seq = valid_roller_sequence()
    out = export_roller_guide_package(tmp_path / "guide", f1, seq)
    assert out["ok"] is True
    assert out["physical_validation"] is False
    assert (tmp_path / "guide" / "guide.md").is_file()
    assert (tmp_path / "guide" / "guide.html").is_file()
    manifest = json.loads((tmp_path / "guide" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["fixture_id"] == "roller-cheeks-v1"

    # Stale views after spacer change must fail export
    v1_build = build_instruction_package(f1, seq)
    f2 = roller_between_cheeks_fixture(spacer_thickness_mm=6.0)
    with pytest.raises(ValueError, match="Stale views"):
        export_roller_guide_package(tmp_path / "guide2", f2, seq, existing_views=v1_build.views)
