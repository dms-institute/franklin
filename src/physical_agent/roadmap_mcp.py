"""MCP tool bindings for Franklin Auto, Print Catalog, Learn Roller Planner,
Care Variants, Procurement Basket Optimizer, Robotics Trials, and Media Pipeline.
"""
from __future__ import annotations

import json
import time
from typing import Any


def register_roadmap_tools(server: Any) -> None:
    """Register deterministic roadmap tools on a FastMCP server instance."""

    @server.tool(structured_output=False)
    def diagnose_auto_case_tool(
        component_category: str = "unknown",
        vehicle_variant: str | None = None,
        has_wide_photo: bool = False,
        has_close_symptom_photo: bool = False,
        has_scale_reference: bool = False,
        has_mating_surface_view: bool = False,
        scale_uncertainty_mm: float | None = None,
        symptom_notes: str | None = None,
    ) -> str:
        """Run Franklin Auto blind missing-evidence check and safety/egress referral gate."""
        from physical_agent.hardware.auto_diagnostics import AutoEvidenceInput, diagnose_auto_case

        report = diagnose_auto_case(
            AutoEvidenceInput(
                component_category=component_category,
                vehicle_variant=vehicle_variant,
                has_wide_photo=has_wide_photo,
                has_close_symptom_photo=has_close_symptom_photo,
                has_scale_reference=has_scale_reference,
                has_mating_surface_view=has_mating_surface_view,
                scale_uncertainty_mm=scale_uncertainty_mm,
                symptom_notes=symptom_notes,
            )
        )
        return json.dumps(report.model_dump(), indent=2)

    @server.tool(structured_output=False)
    def compare_auto_options_tool(
        component_category: str,
        mass_g: float,
        print_minutes: float,
        operator_minutes: float = 8.0,
        reprint_failure_rate: float = 0.0,
        stock_part_cost_usd: float | None = None,
        stock_shipping_usd: float | None = None,
        repair_cost_usd: float | None = None,
    ) -> str:
        """Compare repair, stock replacement, and fabrication without inventing missing quotes."""
        from physical_agent.hardware.auto_diagnostics import (
            FabricationCostInputs,
            compare_auto_options,
        )

        cmp = compare_auto_options(
            "mcp-auto-case",
            component_category,
            FabricationCostInputs(
                mass_g=mass_g,
                print_minutes=print_minutes,
                operator_minutes=operator_minutes,
                reprint_failure_rate=reprint_failure_rate,
            ),
            repair_cost_usd=repair_cost_usd,
            stock_part_cost_usd=stock_part_cost_usd,
            stock_shipping_usd=stock_shipping_usd,
        )
        return json.dumps(cmp.model_dump(), indent=2)

    @server.tool(structured_output=False)
    def check_and_replan_roller_fixture_tool(
        spacer_thickness_mm: float = 4.0,
        sequence: list[str] | None = None,
    ) -> str:
        """Check roller-between-cheeks sequence for obstructions and replan with reverse removal."""
        from physical_agent.tutorials.roller_planner import (
            blocked_cover_roller_sequence,
            check_assembly_sequence,
            replan_obstructed_sequence,
            roller_between_cheeks_fixture,
        )

        fixture = roller_between_cheeks_fixture(spacer_thickness_mm=spacer_thickness_mm)
        seq = sequence or blocked_cover_roller_sequence()
        initial = check_assembly_sequence(fixture, seq)
        fixed_seq, fixed = replan_obstructed_sequence(fixture, seq)
        return json.dumps(
            {
                "initial": initial.model_dump(),
                "replanned_sequence": fixed_seq,
                "replanned": fixed.model_dump(),
                "physical_validation": False,
            },
            indent=2,
        )

    @server.tool(structured_output=False)
    def list_care_mechanism_variants_tool() -> str:
        """List Franklin Care fork and bowl/cup stabilizer comparison variants (bench-only)."""
        from physical_agent.hardware.care_designs import (
            bowl_cup_stabilizer_variants,
            thumb_operated_fork_variants,
        )

        return json.dumps(
            {
                "fork_variants": [v.model_dump() for v in thumb_operated_fork_variants()],
                "stabilizer_variants": [v.model_dump() for v in bowl_cup_stabilizer_variants()],
                "physical_validation": False,
            },
            indent=2,
        )

    @server.tool(structured_output=False)
    def optimize_procurement_baskets_tool(
        requirements: dict[str, int],
        offers: list[dict[str, Any]],
        now_epoch: float | None = None,
    ) -> str:
        """Compare cheapest-complete vs earliest-complete baskets (never executes checkout)."""
        from physical_agent.hardware.basket_optimizer import FeedOffer, optimize_baskets

        parsed = [FeedOffer.model_validate(o) for o in offers]
        res = optimize_baskets(
            requirements,
            parsed,
            now_epoch=now_epoch if now_epoch is not None else time.time(),
        )
        return json.dumps(res.model_dump(), indent=2)

    @server.tool(structured_output=False)
    def audit_wren4_bom_tool(
        lines: list[dict[str, Any]],
        simulation_verified: bool = False,
        bench_verified: bool = False,
        flight_verified: bool = False,
    ) -> str:
        """Audit Wren 4 BOM against $130-$150 target with separate shipping/tax and flight gates."""
        from physical_agent.hardware.robotics_trials import WrenBomLine, audit_wren4_bom

        parsed = [WrenBomLine.model_validate(row) for row in lines]
        audit = audit_wren4_bom(
            parsed,
            simulation_verified=simulation_verified,
            bench_verified=bench_verified,
            flight_verified=flight_verified,
        )
        return json.dumps(audit.model_dump(), indent=2)

    @server.tool(structured_output=False)
    def build_revision_media_bundle_tool(
        design_id: str,
        title: str,
        revision_sha256: str,
        includes_simulation: bool = True,
    ) -> str:
        """Generate the 9-asset revision-linked Franklin Media bundle with simulation labels."""
        from physical_agent.tutorials.media_pipeline import build_revision_media_bundle

        bundle = build_revision_media_bundle(
            design_id, title, revision_sha256, includes_simulation=includes_simulation
        )
        return json.dumps(bundle.model_dump(), indent=2)
