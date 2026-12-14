"""Franklin Robotics terrain comparison harness, docking/swap tracker, and Wren 4 BOM audit
(Roadmap Ch. 15 & DMSI-Implementation.md).

Keeps simulation, bench, and field/flight evidence strictly separate. Never
treats a render or simulation pass as a field trial or flight validation.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

PlatformKind = Literal["wheeled", "legged", "tracked", "hybrid"]
TerrainKind = Literal["flat", "rutted", "sloped"]


class TerrainRunRecord(BaseModel):
    platform: PlatformKind
    terrain: TerrainKind
    run_index: int = Field(ge=1)
    payload_kg: float = Field(ge=0.0)
    completed: bool
    interventions: int = Field(default=0, ge=0)
    energy_wh: float | None = Field(default=None, ge=0.0)
    recovery_seconds: float = Field(default=0.0, ge=0.0)
    source: Literal["simulation", "field_inert_load"] = "simulation"


class PlatformTerrainSummary(BaseModel):
    platform: PlatformKind
    runs_recorded: int
    target_runs: int
    completion_rate: float | None
    total_interventions: int
    mean_energy_wh: float | None


class TerrainMatrixReport(BaseModel):
    expected_total_runs: int = 45
    recorded_total_runs: int
    matrix_complete: bool
    by_platform: list[PlatformTerrainSummary]
    legs_premium_usd_per_extra_hour: float | None = None
    physical_validation: bool = False


class DockingTrialSummary(BaseModel):
    platform: PlatformKind
    attempts: int
    successes: int
    success_rate: float | None
    implied_monthly_interventions_at_4_per_day: float | None
    tool_swaps_completed: int
    powered_tools_allowed: bool
    physical_validation: bool = False


class WrenBomLine(BaseModel):
    part_id: str
    category: str
    unit_cost_usd: float = Field(ge=0.0)
    quantity: int = Field(default=1, gt=0)
    shipping_usd: float = Field(default=0.0, ge=0.0)
    tax_usd: float = Field(default=0.0, ge=0.0)
    printable_alternative_usd: float | None = Field(default=None, ge=0.0)


class WrenBomAuditReport(BaseModel):
    merchandise_subtotal_usd: float
    shipping_total_usd: float
    tax_total_usd: float
    delivered_total_usd: float
    target_min_usd: float
    target_max_usd: float
    within_target_band: bool
    over_target_usd: float
    potential_printable_savings_usd: float
    simulation_verified: bool
    bench_verified: bool
    flight_verified: bool
    physical_validation: bool


def evaluate_terrain_matrix(
    runs: list[TerrainRunRecord],
    *,
    legs_extra_cost_usd: float | None = None,
    legs_extra_hours_per_year: float | None = None,
    service_years: float = 5.0,
) -> TerrainMatrixReport:
    """Summarize the 3-platform x 3-terrain x 5-run equal-payload comparison matrix."""
    platforms: list[PlatformKind] = ["wheeled", "legged", "tracked"]
    summaries: list[PlatformTerrainSummary] = []

    for p in platforms:
        pruns = [r for r in runs if r.platform == p]
        rate = round(sum(1 for r in pruns if r.completed) / len(pruns), 4) if pruns else None
        energies = [r.energy_wh for r in pruns if r.energy_wh is not None]
        mean_e = round(sum(energies) / len(energies), 3) if energies else None
        summaries.append(
            PlatformTerrainSummary(
                platform=p,
                runs_recorded=len(pruns),
                target_runs=15,
                completion_rate=rate,
                total_interventions=sum(r.interventions for r in pruns),
                mean_energy_wh=mean_e,
            )
        )

    premium = None
    if (
        legs_extra_cost_usd is not None
        and legs_extra_hours_per_year is not None
        and legs_extra_hours_per_year > 0
        and service_years > 0
    ):
        premium = round(legs_extra_cost_usd / (legs_extra_hours_per_year * service_years), 4)

    field_complete = (
        len(runs) >= 45
        and all(s.runs_recorded >= 15 for s in summaries)
        and all(r.source == "field_inert_load" for r in runs)
    )
    return TerrainMatrixReport(
        expected_total_runs=45,
        recorded_total_runs=len(runs),
        matrix_complete=all(s.runs_recorded >= 15 for s in summaries),
        by_platform=summaries,
        legs_premium_usd_per_extra_hour=premium,
        physical_validation=field_complete,
    )


def evaluate_docking_and_swaps(
    platform: PlatformKind,
    *,
    docking_attempts: int,
    docking_successes: int,
    inert_tool_swaps_completed: int = 0,
    specialist_powered_tool_review_signed: bool = False,
) -> DockingTrialSummary:
    """Evaluate docking reliability and gate powered outdoor tools on specialist review."""
    if docking_successes > docking_attempts or docking_attempts < 0 or docking_successes < 0:
        raise ValueError("Invalid docking success/attempt counts")
    rate = round(docking_successes / docking_attempts, 4) if docking_attempts > 0 else None
    fail_rate = (1.0 - rate) if rate is not None else None
    # Roadmap Ch. 15: 4 returns/day * 30 days = 120 returns/month
    monthly_int = round(fail_rate * 120.0, 2) if fail_rate is not None else None
    return DockingTrialSummary(
        platform=platform,
        attempts=docking_attempts,
        successes=docking_successes,
        success_rate=rate,
        implied_monthly_interventions_at_4_per_day=monthly_int,
        tool_swaps_completed=inert_tool_swaps_completed,
        powered_tools_allowed=specialist_powered_tool_review_signed,
        physical_validation=False,
    )


def audit_wren4_bom(
    lines: list[WrenBomLine],
    *,
    target_min_usd: float = 130.0,
    target_max_usd: float = 150.0,
    simulation_verified: bool = False,
    bench_verified: bool = False,
    flight_verified: bool = False,
) -> WrenBomAuditReport:
    """Audit Wren 4 BOM against target band with shipping/tax tracked separately."""
    merch = round(sum(row.unit_cost_usd * row.quantity for row in lines), 2)
    ship = round(sum(row.shipping_usd for row in lines), 2)
    tax = round(sum(row.tax_usd for row in lines), 2)
    delivered = round(merch + ship + tax, 2)
    savings = round(
        sum(
            max(0.0, (row.unit_cost_usd - row.printable_alternative_usd) * row.quantity)
            for row in lines
            if row.printable_alternative_usd is not None
        ),
        2,
    )
    return WrenBomAuditReport(
        merchandise_subtotal_usd=merch,
        shipping_total_usd=ship,
        tax_total_usd=tax,
        delivered_total_usd=delivered,
        target_min_usd=target_min_usd,
        target_max_usd=target_max_usd,
        within_target_band=(target_min_usd <= merch <= target_max_usd),
        over_target_usd=round(max(0.0, merch - target_max_usd), 2),
        potential_printable_savings_usd=savings,
        simulation_verified=simulation_verified,
        bench_verified=bench_verified,
        flight_verified=flight_verified,
        physical_validation=bool(bench_verified and flight_verified),
    )
