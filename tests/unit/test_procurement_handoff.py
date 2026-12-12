"""Procurement handoff contract tests, without network calls."""
from physical_agent.hardware.procurement import DIYFPV_MCP, procurement_handoff


def test_provider_is_optional_and_not_claimed_queried():
    shopping = {
        "order": [{"part_id": "motor", "quantity": 4, "order_as": "Example motor"}],
        "fabricate": [{"part_id": "frame", "quantity": 1}],
        "unresolved": [{"part_id": "connector"}],
    }
    result = procurement_handoff(shopping, "test design")
    assert result["request"]["optional_provider"]["url"] == DIYFPV_MCP
    assert result["request"]["optional_provider"]["status"] == "not_queried"
    assert result["request"]["order"][0]["quantity"] == 4
    assert result["request"]["purchase_authorized"] is False
    assert "DIYFPV.COM" in result["prompt"]
    assert "explicitly approves" in result["prompt"]
    assert "do not scrape" in result["prompt"]
    assert procurement_handoff(shopping, "test design") == result
