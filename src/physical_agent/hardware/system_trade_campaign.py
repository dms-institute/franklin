"""Join a Franklin engineering episode to a single landed-cost basket per candidate.

The candidate and purchase manifests are authored inputs; discovery is advisory.
No order, design adoption, or hardware validation is performed by this module.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from .merchant_feed import discover_candidates
from .price_index import optimize_basket
from .system_trade import compare_systems


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, default=str).encode()).hexdigest()


def _unique(rows, key):
    result = {row[key]: row for row in rows}
    if len(result) != len(rows) or not result or any(not isinstance(k, str) or not k for k in result):
        raise ValueError("empty or duplicate identifiers")
    return result


def rank_campaign(plan, episode, offers, *, now: datetime):
    """Rank a fixed candidate set against fresh reviewed offers and recorded checks.

    Performance is read from the same named evaluated check and result path
    for every candidate. All purchased quantities are combined in one basket
    (including shared items); manual costs are additive and separate.
    """
    if (episode.get("schema") != "franklin.engineering_episode_report.v1"
            or episode.get("artifact_sha256") != digest({k: v for k, v in episode.items()
                                                          if k != "artifact_sha256"})):
        raise ValueError("invalid engineering episode artifact")
    contract = episode["contract"]
    authored = _unique(contract["candidates"], "id")
    tested = _unique(episode["candidate_reports"], "candidate_id")
    manifests = _unique(plan["candidates"], "id")
    if set(authored) != set(tested) or set(authored) != set(manifests):
        raise ValueError("candidate set must match the full engineering episode")
    units = plan["units"]
    if type(units) is not int or units < 1:
        raise ValueError("units must be a positive integer")
    purchase_roles = set(plan["required_purchase_roles"])
    extra_roles = set(plan["required_extra_roles"])
    if (not purchase_roles or "purchased_basket" in extra_roles
            or purchase_roles & extra_roles):
        raise ValueError("purchase and additional cost roles must be disjoint")
    required = {c["id"] for c in contract["checks"] if c["required"]}
    required |= set(plan["required_checks"])
    metric_check = plan["performance_check_id"]
    path = plan["performance_result_path"]
    if (not isinstance(path, list) or not path
            or any(not isinstance(k, str) or not k for k in path)):
        raise ValueError("expected a nonempty result key path")
    required.add(metric_check)
    if "purchase_coverage" in required:
        raise ValueError("reserved check id")
    trade = {k: plan[k] for k in ("currency", "units", "metric", "minimum_metric")}
    if "maximum_first_build_minor" in plan:
        trade["maximum_first_build_minor"] = plan["maximum_first_build_minor"]
    trade.update(required_roles=["purchased_basket", *sorted(extra_roles)],
                 required_checks=[*sorted(required), "purchase_coverage"], candidates=[])
    details = {}
    for name, manifest in sorted(manifests.items()):
        row = tested[name]
        source_hash = digest(authored[name]["source"])
        if row["source_sha256"] != source_hash or manifest["source_sha256"] != source_hash:
            raise ValueError("candidate source binding mismatch: " + name)
        ref = episode["artifact_sha256"] + ":" + name
        check_rows = _unique(row["checks"], "id") if row["checks"] else {}
        checks = {k: {"status": "pass" if (row.get("required_passed") is True
                   and check_rows.get(k, {}).get("passed") is True
                   and check_rows[k].get("evaluated") is True
                   and check_rows[k].get("skipped") is False) else "missing_or_failed",
                     "source": ref + ":" + k} for k in required}
        value = check_rows.get(metric_check, {}).get("result", {})
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        lines = _unique(manifest["purchase"], "part_id")
        request = {"order": [], "unresolved": manifest.get("unresolved", [])}
        covered = set()
        for part, line in sorted(lines.items()):
            qty, scope, role = line["quantity"], line["scope"], line["role"]
            if type(qty) is not int or qty < 1 or scope not in {"per_unit", "shared"} or role not in purchase_roles:
                raise ValueError("invalid purchase line")
            covered.add(role)
            request["order"].append({k: line[k] for k in ("part_id", "sku", "designation", "supply_warning") if k in line} |
                                    {"quantity": qty * units if scope == "per_unit" else qty})
        discovery = discover_candidates(request, offers)
        basket = optimize_basket(request, offers, plan["shipping_minor"],
                                 currency=plan["currency"], destination=plan["destination"], now=now,
                                 delivery_terms=plan["delivery_terms"],
                                 max_age_hours=plan.get("max_age_hours", 24))
        complete = (covered == purchase_roles and basket.get("status") == "complete_purchased_lines"
                    and basket.get("tax_minor") is not None)
        checks["purchase_coverage"] = {"status": "pass" if complete else "missing_or_failed", "source": ref}
        total = basket.get("known_total_minor") if complete else None
        cost = {"id": "purchased_basket", "role": "purchased_basket", "scope": "lot",
                "kind": "estimated" if total else "missing", "total_minor": total,
                "source": digest(basket)}
        # Merchandise split is shown separately; common delivery charges stay in the lot.
        subtotals = {"per_unit_lot": 0, "shared": 0}
        for item in basket.get("items", []):
            scope = lines[item["offer"]["part_id"]]["scope"]
            subtotals["per_unit_lot" if scope == "per_unit" else "shared"] += item["subtotal_minor"]
        extras = manifest["extra_costs"]
        if any(line["scope"] == "lot" for line in extras):
            raise ValueError("additional costs must be per-unit or shared")
        trade["candidates"].append({"id": name, "cost_lines": [cost, *extras], "checks": checks,
            "performance": {"metric": plan["metric"], "value": value if type(value) in (int, float) else None,
                            "kind": "estimated", "source": ref + ":" + metric_check}})
        details[name] = {"basket": basket, "discovery": discovery, "merchandise_by_scope_minor": subtotals,
                         "missing_purchase_roles": sorted(purchase_roles - covered), "source_sha256": source_hash}
    ranking = compare_systems(trade)
    result = {"schema": "franklin.system_trade_campaign.v1", "episode_sha256": episode["artifact_sha256"],
              "ranking": ranking, "details": details, "price_as_of": now.isoformat(),
              "physical_validation": False, "purchase_authorized": False}
    result["artifact_sha256"] = digest({"plan": plan, "result": result})
    return result
