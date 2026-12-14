"""Franklin Care assistive designs, risk gating, and bench evaluation harness
(Roadmap Ch. 10-13 & DMSI-Implementation.md).

Separates mechanical bench performance, food-contact/cleaning review,
high-risk stability/load/entrapment/electrical review, and clinical/site
approval. Never claims food-contact suitability from a filament label alone.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

HIGH_RISK_CARE_CATEGORIES: frozenset[str] = frozenset(
    {
        "toileting_aid",
        "shower_seat",
        "mattress_wedge",
        "powered_lift",
        "transfer_aid",
    }
)

FOOD_CONTACT_CATEGORIES: frozenset[str] = frozenset(
    {
        "utensil",
        "eating_aid",
        "drinking_aid",
    }
)


class CareMechanismSpec(BaseModel):
    mechanism_id: str
    title: str
    category: str
    variant_kind: str
    bounding_box_mm: tuple[float, float, float]
    solid_volume_cm3: float = Field(gt=0)
    assumed_density_g_cm3: float = Field(default=1.24, gt=0)
    filament_usd_per_kg: float = Field(default=22.0, gt=0)
    assembly_minutes: float = Field(default=10.0, ge=0)
    labor_usd_per_hour: float = Field(default=24.0, ge=0)
    removable_for_cleaning: bool = False
    food_contact_review_required: bool = False
    high_risk_review_required: bool = False
    evidence_class: Literal["declared", "estimated"] = "estimated"
    physical_validation: bool = False

    @property
    def solid_mass_g(self) -> float:
        return round(self.solid_volume_cm3 * self.assumed_density_g_cm3, 2)

    @property
    def solid_material_cost_usd(self) -> float:
        return round((self.solid_mass_g / 1000.0) * self.filament_usd_per_kg, 2)

    @property
    def assembly_labor_cost_usd(self) -> float:
        return round((self.assembly_minutes / 60.0) * self.labor_usd_per_hour, 2)


class CareBenchTrialRecord(BaseModel):
    mechanism_id: str
    category: str
    cycles_completed: int = Field(ge=0)
    target_cycles: int = Field(default=100, gt=0)
    peak_actuation_force_n: float | None = Field(default=None, ge=0)
    reset_failures: int = Field(default=0, ge=0)
    slips_or_spills: int = Field(default=0, ge=0)
    residue_traps_found: int = Field(default=0, ge=0)
    cleaning_seconds: float | None = Field(default=None, ge=0)
    qualified_food_contact_signed: bool = False
    qualified_safety_review_signed: bool = False


class CareBenchEvaluation(BaseModel):
    mechanism_id: str
    bench_pass: bool
    ready_for_human_pilot: bool
    blocking_reasons: list[str]
    evidence_stage: Literal["bench_screen", "blocked"]
    physical_validation: bool = False


def thumb_operated_fork_variants() -> list[CareMechanismSpec]:
    """Return the three Franklin Care thumb-operated fork comparison mechanisms."""
    return [
        CareMechanismSpec(
            mechanism_id="care-fork-flex-arm",
            title="Thumb-operated fork (printed flex arm)",
            category="utensil",
            variant_kind="flex_arm_printed",
            bounding_box_mm=(181.3, 26.0, 20.4),
            solid_volume_cm3=35.19,
            assumed_density_g_cm3=1.24,
            assembly_minutes=10.0,
            removable_for_cleaning=False,
            food_contact_review_required=True,
        ),
        CareMechanismSpec(
            mechanism_id="care-fork-geared-slider",
            title="Thumb-operated fork (reversible geared slider)",
            category="utensil",
            variant_kind="reversible_geared_slider",
            bounding_box_mm=(182.0, 28.0, 22.0),
            solid_volume_cm3=38.4,
            assumed_density_g_cm3=1.24,
            assembly_minutes=14.0,
            removable_for_cleaning=True,
            food_contact_review_required=True,
        ),
        CareMechanismSpec(
            mechanism_id="care-fork-metal-pusher",
            title="Removable pusher clip for standard metal fork",
            category="utensil",
            variant_kind="removable_cutlery_pusher",
            bounding_box_mm=(96.0, 24.0, 18.0),
            solid_volume_cm3=14.2,
            assumed_density_g_cm3=1.24,
            assembly_minutes=6.0,
            removable_for_cleaning=True,
            food_contact_review_required=True,
        ),
    ]


def bowl_cup_stabilizer_variants() -> list[CareMechanismSpec]:
    """Return the bowl/cup stabilizer comparison mechanisms (Roadmap Ch. 11)."""
    return [
        CareMechanismSpec(
            mechanism_id="care-stabilizer-soft-jaw",
            title="Soft-jaw weighted base with separate open/close buttons & cup riser",
            category="eating_aid",
            variant_kind="soft_jaw_dual_button",
            bounding_box_mm=(195.0, 195.0, 62.0),
            solid_volume_cm3=215.0,
            assembly_minutes=18.0,
            removable_for_cleaning=True,
            food_contact_review_required=True,
        ),
        CareMechanismSpec(
            mechanism_id="care-stabilizer-plastic-slider",
            title="All-plastic 3-jaw spiral slider & ratchet base with removable ballast",
            category="eating_aid",
            variant_kind="all_plastic_slider_ratchet",
            bounding_box_mm=(190.0, 190.0, 56.0),
            solid_volume_cm3=188.0,
            assembly_minutes=15.0,
            removable_for_cleaning=True,
            food_contact_review_required=True,
        ),
    ]


def independent_living_mount_spec(
    mechanism_id: str, title: str, category: str, volume_cm3: float = 42.0
) -> CareMechanismSpec:
    """Create a mount or independent-living aid spec with explicit high-risk gating."""
    cat = category.strip().lower()
    return CareMechanismSpec(
        mechanism_id=mechanism_id,
        title=title,
        category=cat,
        variant_kind="snap_on_mount"
        if cat not in HIGH_RISK_CARE_CATEGORIES
        else "high_risk_device",
        bounding_box_mm=(110.0, 85.0, 65.0),
        solid_volume_cm3=volume_cm3,
        removable_for_cleaning=True,
        food_contact_review_required=(cat in FOOD_CONTACT_CATEGORIES),
        high_risk_review_required=(cat in HIGH_RISK_CARE_CATEGORIES),
    )


def evaluate_care_bench_trial(trial: CareBenchTrialRecord) -> CareBenchEvaluation:
    """Evaluate bench performance and enforce food-contact / high-risk review gates."""
    cat = trial.category.strip().lower()
    blockers: list[str] = []

    if trial.cycles_completed < trial.target_cycles:
        blockers.append(f"incomplete_cycles:{trial.cycles_completed}/{trial.target_cycles}")
    if trial.reset_failures > 0:
        blockers.append(f"reset_failures:{trial.reset_failures}")
    if trial.slips_or_spills > 0:
        blockers.append(f"slips_or_spills:{trial.slips_or_spills}")
    if trial.residue_traps_found > 0:
        blockers.append(f"residue_traps:{trial.residue_traps_found}")

    bench_pass = len(blockers) == 0

    pilot_blockers = list(blockers)
    if cat in FOOD_CONTACT_CATEGORIES and not trial.qualified_food_contact_signed:
        pilot_blockers.append("food_contact_qualified_review_missing")
    if cat in HIGH_RISK_CARE_CATEGORIES and not trial.qualified_safety_review_signed:
        pilot_blockers.append("high_risk_stability_load_entrapment_review_missing")

    return CareBenchEvaluation(
        mechanism_id=trial.mechanism_id,
        bench_pass=bench_pass,
        ready_for_human_pilot=(len(pilot_blockers) == 0),
        blocking_reasons=pilot_blockers,
        evidence_stage="bench_screen" if bench_pass else "blocked",
        physical_validation=False,
    )
