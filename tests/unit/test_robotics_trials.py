from __future__ import annotations

import pytest

from physical_agent.hardware.robotics_trials import (
    TerrainRunRecord,
    WrenBomLine,
    audit_wren4_bom,
    evaluate_docking_and_swaps,
    evaluate_terrain_matrix,
)


def test_terrain_matrix_and_legs_premium_calculation():
    # Roadmap Ch. 15: $1,500 extra for legs saving 15 h/yr over 5 yr -> $20/extra hour
    runs = [
        TerrainRunRecord(
            platform="wheeled",
            terrain="flat",
            run_index=1,
            payload_kg=5.0,
            completed=True,
            energy_wh=42.0,
        ),
        TerrainRunRecord(
            platform="legged",
            terrain="rutted",
            run_index=1,
            payload_kg=5.0,
            completed=True,
            energy_wh=78.0,
        ),
    ]
    report = evaluate_terrain_matrix(
        runs, legs_extra_cost_usd=1500.0, legs_extra_hours_per_year=15.0, service_years=5.0
    )
    assert report.matrix_complete is False
    assert report.physical_validation is False
    assert report.legs_premium_usd_per_extra_hour == pytest.approx(20.0)


def test_docking_reliability_and_powered_tool_gate():
    # Roadmap Ch. 15: 19/20 = 95% -> ~6 interventions/month at 4 returns/day
    dock = evaluate_docking_and_swaps(
        "wheeled",
        docking_attempts=20,
        docking_successes=19,
        inert_tool_swaps_completed=30,
        specialist_powered_tool_review_signed=False,
    )
    assert dock.success_rate == pytest.approx(0.95)
    assert dock.implied_monthly_interventions_at_4_per_day == pytest.approx(6.0)
    assert dock.powered_tools_allowed is False
    assert dock.physical_validation is False


def test_wren4_bom_audit_separates_shipping_tax_and_flight_evidence():
    lines = [
        WrenBomLine(
            part_id="fc-esc",
            category="electronics",
            unit_cost_usd=65.0,
            shipping_usd=6.0,
            tax_usd=4.5,
        ),
        WrenBomLine(
            part_id="motors",
            category="propulsion",
            unit_cost_usd=44.32,
            shipping_usd=5.0,
            tax_usd=3.0,
        ),
        WrenBomLine(
            part_id="frame-kit",
            category="structure",
            unit_cost_usd=32.0,
            printable_alternative_usd=6.0,
        ),
        WrenBomLine(part_id="gps-cam", category="sensors", unit_cost_usd=28.0),
    ]
    # Merchandise subtotal = $169.32 (matches DMSI-Implementation.md provisional figure)
    audit = audit_wren4_bom(
        lines, simulation_verified=True, bench_verified=False, flight_verified=False
    )
    assert audit.merchandise_subtotal_usd == pytest.approx(169.32)
    assert audit.within_target_band is False
    assert audit.over_target_usd == pytest.approx(19.32)
    assert audit.potential_printable_savings_usd == pytest.approx(26.0)
    assert audit.shipping_total_usd == pytest.approx(11.0)
    assert audit.physical_validation is False
