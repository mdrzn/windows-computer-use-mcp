# SPDX-License-Identifier: AGPL-3.0-only
"""Start the real MCP process. Only inspect the tool catalog and model status by default."""

import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "dexterwin", "mcp"],
        env={k: v for k, v in os.environ.items() if k.startswith("DEXTER_") or k == "LOCALAPPDATA"},
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = {t.name for t in (await s.list_tools()).tools}
        assert tools == set(
            [
                "windows",
                "screenshot",
                "click",
                "double_click",
                "move",
                "drag",
                "scroll",
                "press_keys",
                "type_text",
                "act",
                "batch",
                "warmup",
                "status",
                "close",
            ]
        ), tools
        print("tools", len(tools))

        async def call(name):
            result = await s.call_tool(name, {})
            assert not result.is_error, result
            print(name, result.content[0].text, flush=True)
            return result

        await call("status")
        if "--warmup" in sys.argv:
            await call("warmup")
            for _ in range(60):
                await asyncio.sleep(3)
                result = await call("status")
                if "ready" in result.content[0].text:
                    await call("close")
                    return
            raise TimeoutError("Model not ready")


asyncio.run(main())
