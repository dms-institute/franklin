from __future__ import annotations

import asyncio
import json

from physical_agent.mcp_server import build_server


def test_roadmap_mcp_tools_are_registered_and_callable():
    server = build_server()
    tools = {t.name for t in asyncio.run(server.list_tools())}
    expected = {
        "diagnose_auto_case_tool",
        "compare_auto_options_tool",
        "check_and_replan_roller_fixture_tool",
        "list_care_mechanism_variants_tool",
        "optimize_procurement_baskets_tool",
        "audit_wren4_bom_tool",
        "build_revision_media_bundle_tool",
    }
    assert expected <= tools

    # Invoke diagnose_auto_case_tool directly through MCP call_tool
    result = asyncio.run(
        server.call_tool("diagnose_auto_case_tool", {"component_category": "door_handle_egress"})
    )
    content = result[0] if isinstance(result, tuple) else result
    payload = json.loads(content[0].text)
    assert payload["safety_referral_required"] is True
    assert payload["physical_validation"] is False
