from __future__ import annotations

import pytest

from physical_agent.hardware.auto_diagnostics import (
    AutoEvidenceInput,
    FabricationCostInputs,
    compare_auto_options,
    compute_fabrication_economics,
    diagnose_auto_case,
)


def test_blind_door_handle_requests_missing_evidence_and_triggers_safety_referral():
    report = diagnose_auto_case(
        AutoEvidenceInput(
            case_id="door-handle-blind",
            component_category="door_handle_egress",
            symptom_notes="Exterior handle feels loose",
        )
    )
    assert report.physical_validation is False
    assert report.safety_referral_required is True
    assert report.diy_fabrication_allowed is False
    assert report.ready_for_cad_stage is False
    assert report.uncertainty_level == "high"
    assert {"vehicle_variant", "wide_photo", "close_symptom_photo", "scale_reference"} <= set(
        report.missing_evidence
    )
    assert len(report.follow_up_questions) >= 4


def test_complete_noncritical_trim_clip_is_ready_for_cad():
    report = diagnose_auto_case(
        AutoEvidenceInput(
            case_id="trim-clip-01",
            component_category="trim_clip",
            vehicle_variant="2020 Honda Civic LX",
            has_wide_photo=True,
            has_close_symptom_photo=True,
            has_scale_reference=True,
            has_mating_surface_view=True,
            extra_angle_count=1,
            scale_uncertainty_mm=0.2,
            withheld_inspection_fault="Broken retention barb",
        )
    )
    assert report.missing_evidence == []
    assert report.safety_referral_required is False
    assert report.diy_fabrication_allowed is True
    assert report.ready_for_cad_stage is True
    assert report.uncertainty_level == "low"
    assert report.withheld_inspection_comparison is not None
    assert report.physical_validation is False


def test_roadmap_clip_economics_and_reprint_sensitivity():
    # Matches Roadmap Ch. 06 illustrative clip job:
    # 20g @ $22/kg ($0.44), 45m @ $1.20/h ($0.90), 8m @ $24/h ($3.20), packing $0.60 -> $5.14
    base = compute_fabrication_economics(
        FabricationCostInputs(
            mass_g=20.0,
            filament_usd_per_kg=22.0,
            print_minutes=45.0,
            printer_usd_per_hour=1.20,
            operator_minutes=8.0,
            operator_usd_per_hour=24.0,
            packing_usd=0.60,
            reprint_failure_rate=0.0,
            selling_price_usd=12.0,
            design_hours=2.0,
            design_usd_per_hour=30.0,
        )
    )
    assert base.direct_cost_single_attempt_usd == pytest.approx(5.14, abs=1e-3)
    assert base.breakeven_sales == 9  # $60 / $6.86 -> ceil = 9

    # 20% reprint failure rate -> 1.25 attempts -> $4.54 * 1.25 + $0.60 = $6.275
    reprint = compute_fabrication_economics(
        FabricationCostInputs(
            mass_g=20.0,
            print_minutes=45.0,
            operator_minutes=8.0,
            packing_usd=0.60,
            reprint_failure_rate=0.20,
        )
    )
    assert reprint.expected_attempts == pytest.approx(1.25)
    assert reprint.expected_direct_cost_usd == pytest.approx(6.275, abs=1e-3)


def test_compare_options_preserves_missing_quotes_and_blocks_safety_fabrication():
    cmp = compare_auto_options(
        "handle-cmp",
        "door_handle_egress",
        FabricationCostInputs(mass_g=40.0, print_minutes=90.0, operator_minutes=10.0),
        stock_part_cost_usd=35.0,
        stock_shipping_usd=None,
    )
    assert cmp.safety_referral_required is True
    assert cmp.physical_validation is False
    by_opt = {o.option: o for o in cmp.options}
    assert by_opt["repair"].evidence_class == "missing"
    assert by_opt["stock_replacement"].delivered_cost_usd is None
    assert by_opt["fabrication"].available is False
