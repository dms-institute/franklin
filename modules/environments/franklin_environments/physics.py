# SPDX-License-Identifier: Apache-2.0
"""Circuit loads, cable losses and airflow of a place, on Franklin Classical's models.

Nothing here fills a gap: a load, rating, voltage or cable that the file does not declare is
listed as missing, and a sum with a missing load is reported as a lower bound.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from physical_agent.harness_gate import HarnessNotAcknowledged

from ._classical import AirPath, FanCurve, FanPoint, WireLoop, solve_airflow
from .place import AirSystem, Part, Place
from .systems import downstream

# NFPA 70 (NEC) 2023, 210.20(A): a branch breaker is rated for at least 125 % of a continuous
# load, which leaves 80 % of its rating.
CONTINUOUS_SHARE = 0.8
# NFPA 70 (NEC) 2023, informational note to 210.19: 3 % drop on a branch. Advice, not a rule.
BRANCH_DROP = 0.03


def circuits(place: Place) -> list[dict[str, Any]]:
    """Every breaker with the declared loads behind it."""
    parts = {part.id: part for part in place.parts}
    rows = []
    for breaker in place.parts:
        if breaker.kind != "breaker":
            continue
        # A load is a part wired to this breaker. Air or water that depends on it draws nothing.
        loads = [part for part in place.parts if breaker.id in part.fed_by]
        missing = [f"{part.id}.watts" for part in loads if part.watts is None]
        missing += [f"{breaker.id}.{key}" for key in ("rating_a", "volts")
                    if getattr(breaker, key) is None]
        watts = sum(part.watts or 0 for part in loads)
        row: dict[str, Any] = {
            "breaker": breaker.id, "loads": [part.id for part in loads],
            "affects": downstream(place, breaker.id), "watts": watts, "amps": None, "share": None,
            "verdict": "missing", "evidence": "missing" if missing else "computed",
            "missing": missing,
        }
        if breaker.volts and breaker.rating_a:
            row["amps"] = watts / breaker.volts
            row["share"] = row["amps"] / breaker.rating_a
            if row["share"] > 1:  # Already too much, whatever is missing.
                row["verdict"] = "over"
            elif row["share"] > CONTINUOUS_SHARE:
                row["verdict"] = "high"
            elif not missing:
                row["verdict"] = "ok"
        rows.append(row)
    for row in rows:
        row["runs"] = [run for part_id in row["loads"]
                       if (run := cable(parts[part_id], parts[row["breaker"]]))]
    return rows


def cable(part: Part, breaker: Part) -> dict[str, Any] | None:
    """The voltage lost in one part's own cable, or None when no cable is declared."""
    if part.run_m is None and part.awg is None:
        return None
    missing = [f"{part.id}.{key}" for key in ("run_m", "awg", "watts")
               if getattr(part, key) is None]
    volts = part.volts or breaker.volts
    if volts is None:
        missing.append(f"{part.id}.volts")
    if missing:
        return {"part": part.id, "evidence": "missing", "missing": missing}
    wire = WireLoop(source=place_source(part), loop_length_m=part.run_m * 2, awg=part.awg)
    amps = part.watts / volts
    drop = amps * wire.resistance_ohm
    return {"part": part.id, "evidence": "computed", "missing": [], "amps": amps,
            "drop_v": drop, "drop_share": drop / volts, "heat_w": amps * drop,
            "verdict": "high" if drop / volts > BRANCH_DROP else "ok"}


def place_source(part: Part) -> str:
    return f"Cable length and gauge declared for {part.name}"


def _flow(system: AirSystem, filter_loss: float) -> dict[str, Any]:
    fan = FanCurve(source=system.source,
                   points=tuple(FanPoint(**point.model_dump()) for point in system.curve))
    path = AirPath(source=system.source, inlet_loss_pa_s2_per_m6=system.inlet_loss,
                   duct_loss_pa_s2_per_m6=system.duct_loss, filter_loss_pa_s2_per_m6=filter_loss)
    return solve_airflow(fan, path)


def airflow(place: Place, today: date) -> list[dict[str, Any]]:
    """Air moved with a clean filter, with one that is due, and an estimate for today."""
    parts = {part.id: part for part in place.parts}
    rows = []
    for system in place.air:
        part = parts[system.filter]
        row: dict[str, Any] = {"system": system.id, "name": system.name, "filter": part.id,
                               "needs_m3_s": system.needs_m3_s, "now": None, "missing": []}
        try:
            row["clean"] = _flow(system, system.filter_loss_clean)
            row["due"] = _flow(system, system.filter_loss_due)
        except HarnessNotAcknowledged:
            rows.append(row | {"evidence": "missing", "verdict": "rules",
                               "missing": ["Franklin's operating rules have not been read"]})
            continue
        row |= {"evidence": "computed", "verdict": "ok"}
        if part.every_days and part.serviced:
            age = max(0.0, (today - part.serviced).days / part.every_days)
            loss = system.filter_loss_clean + age * (
                system.filter_loss_due - system.filter_loss_clean)
            now = _flow(system, max(0.0, loss))
            row["now"] = {"flow_m3_s": now["flow_m3_s"], "evidence": "estimated",
                          "assumes": "the filter loads evenly over its service interval"}
            if system.needs_m3_s and now["flow_m3_s"] < system.needs_m3_s:
                row["verdict"] = "low"
        else:
            row["missing"] = [f"{part.id}.{key}" for key in ("every_days", "serviced")
                              if getattr(part, key) is None]
        rows.append(row)
    return rows
