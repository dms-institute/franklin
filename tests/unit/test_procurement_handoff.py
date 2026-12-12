"""Procurement handoff contract tests, without network calls."""
from physical_agent.hardware.procurement import procurement_handoff


def test_provider_independent_handoff_requires_purchase_approval():
    shopping = {
        "order": [{"part_id": "motor", "quantity": 4, "order_as": "Example motor"}],
        "fabricate": [{"part_id": "frame", "quantity": 1}],
        "unresolved": [{"part_id": "connector"}],
    }
    result = procurement_handoff(shopping, "test design")
    assert result["request"]["order"][0]["quantity"] == 4
    assert result["request"]["purchase_authorized"] is False
    assert "explicitly approves" in result["prompt"]
    assert "direct merchant product URLs" in result["prompt"]
    assert procurement_handoff(shopping, "test design") == result
