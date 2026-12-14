from __future__ import annotations

import pytest

from physical_agent.hardware.print_catalog import (
    CatalogDesignEntry,
    FitAttemptRecord,
    LinkedMediaAsset,
    OfferChannel,
    build_offline_collection,
    detect_stale_media,
    reproduction_summary,
    search_catalog,
)


def _sample_entries() -> list[CatalogDesignEntry]:
    return [
        CatalogDesignEntry(
            design_id="trim-clip-honda-2020",
            title="Civic Interior Trim Clip",
            category="automotive",
            compatible_variants=["2020 Honda Civic", "2021 Honda Civic"],
            required_tools=["FDM printer", "caliper"],
            skill_level="beginner",
            revision_sha256="rev_b2",
            evidence_stage="independent_reproduction",
            safety_critical=False,
            source_mb=5.0,
            guide_mb=2.0,
            video_mb=30.0,
            offers=[
                OfferChannel(channel="download", price_usd=0.0, direct_cost_usd=0.0),
                OfferChannel(channel="kit", price_usd=24.0, direct_cost_usd=14.0),
                OfferChannel(channel="finished_part", price_usd=35.0, direct_cost_usd=23.0),
            ],
            fit_attempts=[
                FitAttemptRecord(
                    builder_id="b1",
                    revision_sha256="rev_b2",
                    reserved_dim_name="barb_width",
                    target_mm=8.0,
                    measured_mm=8.05,
                    tolerance_mm=0.2,
                    passed=True,
                    scrap_g=0.0,
                    independent=True,
                ),
                FitAttemptRecord(
                    builder_id="b2",
                    revision_sha256="rev_b2",
                    reserved_dim_name="barb_width",
                    target_mm=8.0,
                    measured_mm=8.45,
                    tolerance_mm=0.2,
                    passed=False,
                    scrap_g=4.2,
                    failure_reason="over-extrusion on barb",
                    independent=True,
                ),
            ],
            media=[
                LinkedMediaAsset(
                    asset_id="vid-old",
                    kind="video",
                    revision_sha256="rev_a1",
                    uri="/media/clip-a1.mp4",
                    size_mb=30.0,
                ),
                LinkedMediaAsset(
                    asset_id="guide-cur",
                    kind="guide",
                    revision_sha256="rev_b2",
                    uri="/media/clip-b2.html",
                    size_mb=2.0,
                ),
            ],
        ),
        CatalogDesignEntry(
            design_id="door-latch-lever",
            title="Door Latch Safety Lever",
            category="automotive",
            compatible_variants=["2020 Honda Civic"],
            required_tools=["CNC mill"],
            skill_level="advanced",
            revision_sha256="rev_x1",
            evidence_stage="concept",
            safety_critical=True,
            offers=[OfferChannel(channel="custom_design", price_usd=120.0, direct_cost_usd=90.0)],
        ),
    ]


def test_catalog_search_and_shareable_url():
    res = search_catalog(
        _sample_entries(),
        category="automotive",
        compatibility="Honda Civic",
        tool="FDM",
        min_evidence_stage="physical_prototype",
        max_price_usd=25.0,
        exclude_safety_critical=True,
    )
    assert res.total == 1
    assert res.entries[0].design_id == "trim-clip-honda-2020"
    assert res.requires_login is False
    assert "category=automotive" in res.share_query_url


def test_stale_media_detection_and_reproduction_summary():
    entry = _sample_entries()[0]
    stale = detect_stale_media(entry)
    assert [m.asset_id for m in stale] == ["vid-old"]

    summary = reproduction_summary(entry)
    assert summary.independent_attempts == 2
    assert summary.independent_passes == 1
    assert summary.independent_success_rate == pytest.approx(0.5)
    assert summary.failure_reasons == ["over-extrusion on barb"]
    assert summary.total_scrap_g == pytest.approx(4.2)


def test_offline_collection_excludes_safety_critical_and_computes_bandwidth():
    entries = _sample_entries()
    # 50x scaling check matches Roadmap Ch. 08: 7 MB without video, 37 MB with video
    bundle_no_vid = build_offline_collection(
        "field-kit", "Field Kit", entries, include_video=False, bandwidth_mbps=1.0
    )
    assert bundle_no_vid.included_design_ids == ["trim-clip-honda-2020"]
    assert bundle_no_vid.excluded_safety_critical_ids == ["door-latch-lever"]
    assert bundle_no_vid.total_mb == pytest.approx(7.0)
    assert bundle_no_vid.requires_login is False

    bundle_vid = build_offline_collection(
        "field-kit", "Field Kit", entries, include_video=True, bandwidth_mbps=1.0
    )
    assert bundle_vid.total_mb == pytest.approx(37.0)
    assert bundle_vid.estimated_download_minutes > bundle_no_vid.estimated_download_minutes
