"""Franklin Auto blind diagnostic Q&A loop and repair/replace/fabricate comparison.

Implements the deterministic evidence-request and cost-comparison logic for
Franklin Auto:
- Starts from an unexplained photo/symptom record without requiring the fault
  to be named up front.
- Names missing evidence explicitly (`missing` stays `missing`).
- Gates safety-critical and egress components (e.g. door handles/latches) for
  qualified review while allowing noncritical trim clips to proceed to print.
- Compares repair, stock replacement, and fabrication by time and delivered
  cost, including reprint failure-rate sensitivity and design amortization.
- Always keeps `physical_validation = False`.
"""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field

SAFETY_CRITICAL_CATEGORIES: frozenset[str] = frozenset(
    {
        "door_handle_egress",
        "door_latch",
        "braking",
        "steering",
        "airbag_restraint",
        "seatbelt",
        "suspension_structural",
        "fuel_system",
    }
)

NONCRITICAL_PRINTABLE_CATEGORIES: frozenset[str] = frozenset(
    {
        "trim_clip",
        "interior_knob",
        "cup_holder_insert",
        "visor_clip",
        "cable_retainer",
        "console_organizer",
    }
)


class AutoEvidenceInput(BaseModel):
    """Evidence submitted for a Franklin Auto blind diagnostic case."""

    case_id: str = "auto-case-1"
    component_category: str = "unknown"
    vehicle_variant: str | None = None
    has_wide_photo: bool = False
    has_close_symptom_photo: bool = False
    has_scale_reference: bool = False
    has_mating_surface_view: bool = False
    extra_angle_count: int = Field(default=0, ge=0)
    scale_uncertainty_mm: float | None = Field(default=None, ge=0.0)
    symptom_notes: str | None = None
    withheld_inspection_fault: str | None = None


class EvidenceQuestion(BaseModel):
    field: str
    priority: Literal["required", "conditional"]
    question: str
    resolves: str


class AutoDiagnosticReport(BaseModel):
    case_id: str
    component_category: str
    missing_evidence: list[str]
    follow_up_questions: list[EvidenceQuestion]
    uncertainty_level: Literal["high", "medium", "low"]
    safety_referral_required: bool
    safety_referral_reason: str | None = None
    diy_fabrication_allowed: bool
    ready_for_cad_stage: bool
    withheld_inspection_comparison: str | None = None
    evidence_class: Literal["declared", "estimated"] = "declared"
    physical_validation: bool = False


class FabricationCostInputs(BaseModel):
    mass_g: float = Field(gt=0)
    filament_usd_per_kg: float = Field(default=22.0, gt=0)
    print_minutes: float = Field(gt=0)
    printer_usd_per_hour: float = Field(default=1.20, ge=0)
    operator_minutes: float = Field(ge=0)
    operator_usd_per_hour: float = Field(default=24.0, ge=0)
    packing_usd: float = Field(default=0.60, ge=0)
    reprint_failure_rate: float = Field(default=0.0, ge=0.0, lt=1.0)
    selling_price_usd: float | None = Field(default=None, gt=0)
    shipping_and_fees_usd: float = Field(default=0.0, ge=0)
    design_hours: float = Field(default=0.0, ge=0)
    design_usd_per_hour: float = Field(default=30.0, ge=0)


class OptionEstimate(BaseModel):
    option: Literal["repair", "stock_replacement", "fabrication"]
    available: bool
    direct_cost_usd: float | None = None
    delivered_cost_usd: float | None = None
    lead_time_hours: float | None = None
    evidence_class: Literal["declared", "estimated", "missing"]
    notes: str


class FabricationEconomics(BaseModel):
    filament_cost_usd: float
    printer_cost_usd: float
    operator_cost_usd: float
    unpacked_attempt_cost_usd: float
    direct_cost_single_attempt_usd: float
    expected_attempts: float
    expected_direct_cost_usd: float
    contribution_before_design_usd: float | None = None
    design_cost_usd: float
    breakeven_sales: int | None = None
    physical_validation: bool = False


class RepairReplaceFabricateComparison(BaseModel):
    case_id: str
    safety_referral_required: bool
    options: list[OptionEstimate]
    fabrication_economics: FabricationEconomics
    recommended_next_step: str
    physical_validation: bool = False


def diagnose_auto_case(record: AutoEvidenceInput) -> AutoDiagnosticReport:
    """Deterministically identify missing evidence, questions, and safety gates."""
    missing: list[str] = []
    questions: list[EvidenceQuestion] = []

    if not record.vehicle_variant or not record.vehicle_variant.strip():
        missing.append("vehicle_variant")
        questions.append(
            EvidenceQuestion(
                field="vehicle_variant",
                priority="required",
                question="Provide year, make, model, trim, or 17-character VIN.",
                resolves="Part compatibility and body-style geometry",
            )
        )
    if not record.has_wide_photo:
        missing.append("wide_photo")
        questions.append(
            EvidenceQuestion(
                field="wide_photo",
                priority="required",
                question="Take a wide photo showing the component in context on the vehicle.",
                resolves="Location, orientation, and adjacent clearances",
            )
        )
    if not record.has_close_symptom_photo:
        missing.append("close_symptom_photo")
        questions.append(
            EvidenceQuestion(
                field="close_symptom_photo",
                priority="required",
                question="Take a close-up photo of the damaged or loose area.",
                resolves="Failure mode (fracture, missing fastener, worn clip, or linkage)",
            )
        )
    if not record.has_scale_reference:
        missing.append("scale_reference")
        questions.append(
            EvidenceQuestion(
                field="scale_reference",
                priority="required",
                question=(
                    "Place a millimeter ruler or caliper in the same plane and "
                    "retake the close photo."
                ),
                resolves="Dimensional scale and tolerance bounds",
            )
        )
    if not record.has_mating_surface_view:
        missing.append("mating_surface_view")
        questions.append(
            EvidenceQuestion(
                field="mating_surface_view",
                priority="conditional",
                question="Capture the mating surface / mounting bosses from a second angle.",
                resolves="Attachment interface and retention geometry",
            )
        )
    elif record.extra_angle_count == 0 and (
        record.scale_uncertainty_mm is None or record.scale_uncertainty_mm > 0.5
    ):
        questions.append(
            EvidenceQuestion(
                field="extra_angle",
                priority="conditional",
                question="Take one additional angled view to resolve depth and scale uncertainty.",
                resolves="Out-of-plane depth and scale uncertainty > 0.5 mm",
            )
        )

    cat = record.component_category.strip().lower()
    safety_referral = cat in SAFETY_CRITICAL_CATEGORIES
    referral_reason = (
        f"Category '{cat}' affects vehicle operation, egress, or safety; "
        "refer to qualified inspection/service rather than unreviewed DIY fabrication."
        if safety_referral
        else None
    )
    diy_allowed = (not safety_referral) and (cat in NONCRITICAL_PRINTABLE_CATEGORIES)

    if len(missing) >= 3:
        uncertainty: Literal["high", "medium", "low"] = "high"
    elif len(missing) >= 1 or (
        record.scale_uncertainty_mm is not None and record.scale_uncertainty_mm > 0.5
    ):
        uncertainty = "medium"
    else:
        uncertainty = "low"

    ready_for_cad = (len(missing) == 0) and diy_allowed

    withheld_cmp = None
    if record.withheld_inspection_fault:
        withheld_cmp = (
            f"Recorded withheld inspection '{record.withheld_inspection_fault}' "
            f"against {len(missing)} missing evidence items (uncertainty={uncertainty})."
        )

    return AutoDiagnosticReport(
        case_id=record.case_id,
        component_category=cat,
        missing_evidence=missing,
        follow_up_questions=questions,
        uncertainty_level=uncertainty,
        safety_referral_required=safety_referral,
        safety_referral_reason=referral_reason,
        diy_fabrication_allowed=diy_allowed,
        ready_for_cad_stage=ready_for_cad,
        withheld_inspection_comparison=withheld_cmp,
        evidence_class="declared",
        physical_validation=False,
    )


def compute_fabrication_economics(inputs: FabricationCostInputs) -> FabricationEconomics:
    """Compute transparent direct cost, reprint-adjusted expected cost, and breakeven."""
    filament = (inputs.mass_g / 1000.0) * inputs.filament_usd_per_kg
    printer = (inputs.print_minutes / 60.0) * inputs.printer_usd_per_hour
    operator = (inputs.operator_minutes / 60.0) * inputs.operator_usd_per_hour
    unpacked = filament + printer + operator
    single_direct = unpacked + inputs.packing_usd
    expected_attempts = 1.0 / (1.0 - inputs.reprint_failure_rate)
    expected_direct = unpacked * expected_attempts + inputs.packing_usd
    design_cost = inputs.design_hours * inputs.design_usd_per_hour

    contribution: float | None = None
    breakeven: int | None = None
    if inputs.selling_price_usd is not None:
        contribution = round(
            inputs.selling_price_usd - expected_direct - inputs.shipping_and_fees_usd, 4
        )
        if design_cost > 0 and contribution > 0:
            breakeven = int(math.ceil(design_cost / contribution))

    return FabricationEconomics(
        filament_cost_usd=round(filament, 4),
        printer_cost_usd=round(printer, 4),
        operator_cost_usd=round(operator, 4),
        unpacked_attempt_cost_usd=round(unpacked, 4),
        direct_cost_single_attempt_usd=round(single_direct, 4),
        expected_attempts=round(expected_attempts, 4),
        expected_direct_cost_usd=round(expected_direct, 4),
        contribution_before_design_usd=contribution,
        design_cost_usd=round(design_cost, 4),
        breakeven_sales=breakeven,
        physical_validation=False,
    )


def compare_auto_options(
    case_id: str,
    component_category: str,
    fabrication: FabricationCostInputs,
    *,
    repair_cost_usd: float | None = None,
    repair_hours: float | None = None,
    stock_part_cost_usd: float | None = None,
    stock_shipping_usd: float | None = None,
    stock_lead_time_hours: float | None = None,
) -> RepairReplaceFabricateComparison:
    """Compare repair, stock replacement, and fabrication without inventing missing quotes."""
    cat = component_category.strip().lower()
    safety_referral = cat in SAFETY_CRITICAL_CATEGORIES
    econ = compute_fabrication_economics(fabrication)

    repair_opt = OptionEstimate(
        option="repair",
        available=repair_cost_usd is not None,
        direct_cost_usd=repair_cost_usd,
        delivered_cost_usd=repair_cost_usd,
        lead_time_hours=repair_hours,
        evidence_class="declared" if repair_cost_usd is not None else "missing",
        notes="Declared repair estimate."
        if repair_cost_usd is not None
        else "Repair quote missing.",
    )

    stock_delivered = (
        round(stock_part_cost_usd + stock_shipping_usd, 4)
        if (stock_part_cost_usd is not None and stock_shipping_usd is not None)
        else None
    )
    stock_opt = OptionEstimate(
        option="stock_replacement",
        available=stock_part_cost_usd is not None,
        direct_cost_usd=stock_part_cost_usd,
        delivered_cost_usd=stock_delivered,
        lead_time_hours=stock_lead_time_hours,
        evidence_class=(
            "declared"
            if stock_delivered is not None
            else ("estimated" if stock_part_cost_usd is not None else "missing")
        ),
        notes=(
            "Stock replacement quote with shipping."
            if stock_delivered is not None
            else (
                "Stock part price declared, but shipping is missing."
                if stock_part_cost_usd is not None
                else "Stock replacement quote missing."
            )
        ),
    )

    fab_hours = round(
        fabrication.design_hours
        + (fabrication.print_minutes + fabrication.operator_minutes) / 60.0,
        3,
    )
    fab_opt = OptionEstimate(
        option="fabrication",
        available=not safety_referral,
        direct_cost_usd=econ.expected_direct_cost_usd,
        delivered_cost_usd=round(
            econ.expected_direct_cost_usd + fabrication.shipping_and_fees_usd, 4
        ),
        lead_time_hours=fab_hours,
        evidence_class="estimated",
        notes=(
            "Blocked pending qualified safety/egress review."
            if safety_referral
            else "Estimated local fabrication before physical fit verification."
        ),
    )

    if safety_referral:
        rec = (
            "Refer to qualified service or OEM stock replacement; "
            "do not fabricate unreviewed safety/egress part."
        )
    elif stock_delivered is not None and stock_delivered <= (fab_opt.delivered_cost_usd or 0.0):
        rec = (
            "OEM/stock replacement is equal or lower delivered cost; "
            "prefer stock unless customization is required."
        )
    else:
        rec = "Proceed to parametric CAD and single-part physical fit test on the intended fixture."

    return RepairReplaceFabricateComparison(
        case_id=case_id,
        safety_referral_required=safety_referral,
        options=[repair_opt, stock_opt, fab_opt],
        fabrication_economics=econ,
        recommended_next_step=rec,
        physical_validation=False,
    )
