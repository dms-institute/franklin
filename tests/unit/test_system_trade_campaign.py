from copy import deepcopy
from datetime import datetime, timezone
import pytest
from physical_agent.hardware import system_trade_campaign as mod


def fixture():
    source = {"design": "fixture"}
    h = mod.digest(source)
    episode = {"schema": "franklin.engineering_episode_report.v1", "contract": {
        "candidates": [{"id": "a", "source": source}, {"id": "b", "source": source}],
        "checks": [{"id": "test", "required": True}]}, "candidate_reports": []}
    plan = {"currency": "USD", "units": 2, "metric": "service_s", "minimum_metric": 60,
            "required_purchase_roles": ["body", "tool"], "required_extra_roles": ["labor"],
            "required_checks": [], "performance_check_id": "test", "performance_result_path": ["seconds"],
            "shipping_minor": {}, "delivery_terms": {}, "destination": "US", "candidates": []}
    for name, seconds in [("a", 80), ("b", 100)]:
        episode["candidate_reports"].append({"candidate_id": name, "source_sha256": h, "required_passed": True,
            "checks": [{"id": "test", "passed": True, "evaluated": True, "skipped": False,
                        "result": {"seconds": seconds}}]})
        plan["candidates"].append({"id": name, "source_sha256": h, "purchase": [
            {"part_id": name, "role": "body", "quantity": 1, "scope": "per_unit"},
            {"part_id": "tool", "role": "tool", "quantity": 1, "scope": "shared"}],
            "extra_costs": [{"id": "labor", "role": "labor", "kind": "estimated", "scope": "per_unit",
                             "total_minor": 100, "source": "fixture"}]})
    episode["artifact_sha256"] = mod.digest(episode)
    return plan, episode


def fake_basket(req, offers, shipping, **kw):
    qty = {line["part_id"]: line["quantity"] for line in req["order"]}
    assert qty["tool"] == 1
    body = "a" if "a" in qty else "b"
    assert qty[body] == 2
    prices = {"a": 1000, "b": 800, "tool": 500}
    items = [{"offer": {"part_id": part}, "subtotal_minor": prices[part] * q} for part, q in qty.items()]
    return {"status": "complete_purchased_lines", "items": items, "tax_minor": 100,
            "known_total_minor": sum(i["subtotal_minor"] for i in items) + 200}


def test_campaign_costs_and_shared_inventory(monkeypatch):
    plan, episode = fixture()
    monkeypatch.setattr(mod, "optimize_basket", fake_basket)
    monkeypatch.setattr(mod, "discover_candidates", lambda *a: {})
    result = mod.rank_campaign(plan, episode, [], now=datetime(2026, 12, 14, tzinfo=timezone.utc))
    assert result["ranking"]["cheapest_eligible_id"] == "b"
    assert result["ranking"]["results"][1]["first_build_minor"] == 2500
    assert result["details"]["b"]["merchandise_by_scope_minor"] == {"per_unit_lot": 1600, "shared": 500}
    assert not result["purchase_authorized"]


def test_failed_engineering_and_incomplete_quote_cannot_win(monkeypatch):
    plan, episode = fixture()
    episode["candidate_reports"][0]["required_passed"] = False
    episode["artifact_sha256"] = mod.digest({k:v for k,v in episode.items() if k != "artifact_sha256"})
    monkeypatch.setattr(mod, "discover_candidates", lambda *a: {})
    monkeypatch.setattr(mod, "optimize_basket", lambda *a, **kw: {"status": "partial"})
    result = mod.rank_campaign(plan, episode, [], now=datetime(2026, 12, 14, tzinfo=timezone.utc))
    assert result["ranking"]["cheapest_eligible_id"] is None
    assert "check:test" in result["ranking"]["results"][0]["issues"]


def test_tamper_and_candidate_truncation_refused():
    plan, episode = fixture()
    altered = deepcopy(episode)
    altered["candidate_reports"].pop()
    with pytest.raises(ValueError, match="artifact"):
        mod.rank_campaign(plan, altered, [], now=datetime.now(timezone.utc))
    altered["artifact_sha256"] = mod.digest({k:v for k,v in altered.items() if k != "artifact_sha256"})
    with pytest.raises(ValueError, match="candidate set"):
        mod.rank_campaign(plan, altered, [], now=datetime.now(timezone.utc))
