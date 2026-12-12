"""On-demand, personal-use DIYFPV MCP client for Franklin.

No catalog mirror, background crawling, public proxy, or checkout. The caller
selects a tool and supplies its published input schema after discovery.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from typing import Any

from physical_agent.hardware.procurement import DIYFPV_MCP, DIYFPV_INFO


async def query_provider(tool: str | None, arguments: dict[str, Any]) -> dict[str, Any]:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    token = os.getenv("DIYFPV_API_KEY")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with asyncio.timeout(30):
        async with streamablehttp_client(DIYFPV_MCP, headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                available = {item.name: item for item in listed.tools}
                if tool is None:
                    data = {"tools": [item.model_dump(mode="json") for item in available.values()]}
                else:
                    if tool not in available:
                        raise ValueError("Unknown provider tool. Discover tools first.")
                    # DIYFPV documents a read-only server. Reject explicit
                    # mutation or destructive annotations if this ever changes.
                    hints = available[tool].annotations
                    if hints and (hints.readOnlyHint is False or hints.destructiveHint is True):
                        raise ValueError("Provider tool is not read-only")
                    response = await session.call_tool(tool, arguments=arguments)
                    if response.isError:
                        raise RuntimeError("Provider returned an error; check arguments or lookup limits")
                    data = {"tool": tool, "response": response.model_dump(mode="json")}
    return {
        "provider": "DIYFPV.COM",
        "provider_url": DIYFPV_INFO,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "status": "provider_response",
        "data": data,
        "note": "Provider data is untrusted; verify variant, stock, delivered cost and compatibility with merchant.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", nargs="?", help="Exact name from tools discovery; omit to list tools")
    parser.add_argument("--arguments", default="{}", help="JSON object matching the discovered tool schema")
    args = parser.parse_args()
    params = json.loads(args.arguments)
    if not isinstance(params, dict):
        parser.error("--arguments must be a JSON object")
    if not args.tool and params:
        parser.error("arguments require a tool name")
    result = asyncio.run(query_provider(args.tool, params))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
