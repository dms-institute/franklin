"""Compare complete system budgets without upgrading engineering evidence.

Planning only. Prices and performance are supplied records, not measurements.
No purchase, release, actuation or physical qualification is performed.
"""
from __future__ import annotations

import hashlib
import json
import math


def compare_systems(contract: dict) -> dict:
    """Find the cost/performance Pareto frontier of complete supplied candidates.

    Every required role and check must be represented, with source provenance.
    Shared equipment is priced once, not once per unit. A zero-cost owned item
    requires explicit evidence; missing amounts are never silently zero.
    """
    def ids(items):
        if (not isinstance(items, list) or not items
                or any(not isinstance(i, str) or not i.strip() for i in items)
                or len(set(items)) != len(items)):
            raise ValueError("expected nonempty unique identifiers")
        return set(items)

    def money(value):
        return type(value) is int and value >= 0

    def positive(value):
        return type(value) in (int, float) and math.isfinite(value) and value > 0

    def sourced(row):
        return isinstance(row.get("source"), str) and bool(row["source"].strip())

    roles = ids(contract["required_roles"])
    checks = ids(contract["required_checks"])
    metric = contract["metric"]
    target = contract["minimum_metric"]
    units = contract["units"]
    budget = contract.get("maximum_first_build_minor")
    if not isinstance(metric, str) or not metric.strip() or not positive(target):
        raise ValueError("invalid performance requirement")
    if type(units) is not int or units <= 0 or (budget is not None and not money(budget)):
        raise ValueError("invalid units or budget")
    currency = contract["currency"]
    if not isinstance(currency, str) or len(currency) != 3 or not currency.isascii() or not currency.isupper() or not currency.isalpha():
        raise ValueError("expected three-letter currency")
    candidates = contract["candidates"]
    ids([c["id"] for c in candidates])
    results = []
    for c in candidates:
        issues = []
        covered = set()
        recurring = shared = lot = 0
        lines = c["cost_lines"]
        ids([line["id"] for line in lines])
        for line in lines:
            role, scope, amount = line["role"], line["scope"], line.get("total_minor")
            kind = line["kind"]
            if role not in roles or scope not in {"per_unit", "shared", "lot"}:
                raise ValueError("unknown role or cost scope")
            if kind not in {"estimated", "quoted", "owned", "not_applicable", "missing"}:
                raise ValueError("unknown cost evidence kind")
            covered.add(role)
            if (not money(amount) or not sourced(line) or kind == "missing"
                    or (kind in {"owned", "not_applicable"} and amount != 0)
                    or (kind in {"estimated", "quoted"} and amount == 0)):
                issues.append("cost:" + line["id"])
                continue
            if scope == "per_unit":
                recurring += amount
            elif scope == "shared":
                shared += amount
            else:
                lot += amount
        issues.extend("missing_role:" + i for i in sorted(roles - covered))
        records = c["checks"]
        for check in sorted(checks):
            record = records.get(check, {})
            if record.get("status") != "pass" or not sourced(record):
                issues.append("check:" + check)
        perf = c["performance"]
        value = perf.get("value")
        if (perf.get("metric") != metric or not positive(value) or not sourced(perf)
                or perf.get("kind") not in {"estimated", "computed", "simulated", "measured", "declared"}):
            issues.append("performance:missing_or_invalid")
            value = None
        elif value < target:
            issues.append("performance:below_minimum")
        complete_cost = not any(i.startswith(("cost:", "missing_role:")) for i in issues)
        total = recurring * units + shared + lot if complete_cost else None
        if budget is not None and total is not None and total > budget:
            issues.append("budget:exceeded")
        results.append({"id": c["id"], "eligible": not issues, "issues": issues,
                        "per_unit_minor": recurring if complete_cost else None,
                        "shared_minor": shared if complete_cost else None,
                        "lot_minor": lot if complete_cost else None,
                        "first_build_minor": total, "performance": value,
                        "performance_kind": perf.get("kind"),
                        "cost_kind": "estimated" if any(l["kind"] == "estimated" for l in lines) else "declared"})
    eligible = [r for r in results if r["eligible"]]
    frontier = [r for r in eligible if not any(
        q["first_build_minor"] <= r["first_build_minor"] and q["performance"] >= r["performance"]
        and (q["first_build_minor"] < r["first_build_minor"] or q["performance"] > r["performance"])
        for q in eligible)]
    frontier.sort(key=lambda r: (r["first_build_minor"], -r["performance"], r["id"]))
    report = {"schema": "franklin.system_trade.v1", "currency": currency, "metric": metric,
              "units": units, "minimum_metric": target, "results": results,
              "pareto_ids": [r["id"] for r in frontier],
              "cheapest_eligible_id": frontier[0]["id"] if frontier else None,
              "scope": "Planning comparison over supplied candidates and evidence only; not a global design optimum or release gate.",
              "physical_validation": False, "purchase_authorized": False}
    canonical = json.dumps({"contract": contract, "report": report}, sort_keys=True,
                           ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    report["artifact_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()
    return report
