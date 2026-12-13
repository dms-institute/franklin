"""Exercise the same orientation handshake as external MCP clients."""

import json


async def orient_client(client):
    response = await client.call_tool("get_harness_instructions", {})
    contract = json.loads(response.content[0].text)["harness"]
    response = await client.call_tool(
        "acknowledge_harness_instructions",
        {
            "version": contract["version"],
            "content_sha256": contract["content_sha256"],
            "confirmed": True,
        },
    )
    assert json.loads(response.content[0].text)["ok"]
