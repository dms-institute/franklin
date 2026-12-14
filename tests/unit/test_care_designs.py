from __future__ import annotations

import pytest

from physical_agent.hardware.care_designs import (
    CareBenchTrialRecord,
    bowl_cup_stabilizer_variants,
    evaluate_care_bench_trial,
    independent_living_mount_spec,
    thumb_operated_fork_variants,
)


def test_fork_variants_match_roadmap_geometry_and_labor_sensitivity():
    variants = {v.variant_kind: v for v in thumb_operated_fork_variants()}
    flex = variants["flex_arm_printed"]
    # Roadmap Ch. 10: 35.19 cm3 * 1.24 g/cm3 = 43.6356 g -> 43.64g, ~$0.96 material, $4.00 labor
    assert flex.solid_mass_g == pytest.approx(43.64, abs=0.02)
    assert flex.solid_material_cost_usd == pytest.approx(0.96, abs=0.01)
    assert flex.assembly_labor_cost_usd == pytest.approx(4.00, abs=0.01)
    assert flex.food_contact_review_required is True
    assert flex.physical_validation is False


def test_bench_trial_blocks_human_pilot_without_food_contact_review():
    res = evaluate_care_bench_trial(
        CareBenchTrialRecord(
            mechanism_id="care-fork-geared-slider",
            category="utensil",
            cycles_completed=100,
            target_cycles=100,
            peak_actuation_force_n=6.2,
            reset_failures=0,
            residue_traps_found=0,
            cleaning_seconds=45.0,
            qualified_food_contact_signed=False,
        )
    )
    assert res.bench_pass is True
    assert res.ready_for_human_pilot is False
    assert "food_contact_qualified_review_missing" in res.blocking_reasons
    assert res.physical_validation is False


def test_high_risk_independent_living_categories_are_gated():
    mount = independent_living_mount_spec(
        "wc-cup", "Snap-on wheelchair cup mount", "wheelchair_mount"
    )
    assert mount.high_risk_review_required is False

    seat = independent_living_mount_spec("sh-seat", "Shower seat", "shower_seat")
    assert seat.high_risk_review_required is True
    ev = evaluate_care_bench_trial(
        CareBenchTrialRecord(
            mechanism_id="sh-seat",
            category="shower_seat",
            cycles_completed=100,
            qualified_safety_review_signed=False,
        )
    )
    assert ev.ready_for_human_pilot is False
    assert "high_risk_stability_load_entrapment_review_missing" in ev.blocking_reasons
    assert len(bowl_cup_stabilizer_variants()) == 2
