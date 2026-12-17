"""Exercise a running MCP simulator over loopback HTTP."""
import asyncio
import base64
from io import BytesIO

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image


async def check(turns=True):
    url = "http://127.0.0.1:8765/mcp"
    async with (
        httpx.AsyncClient(trust_env=False) as client,
        streamable_http_client(url, http_client=client) as (reader, writer, _),
    ):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            required = {"observe", "step", "ask_owner", "answer_owner", "recall",
                        "say", "route", "remember_object", "portrait", "rename_person", "forget_person"}
            assert required <= {tool.name for tool in tools.tools}
            frame = await session.call_tool("observe", {})
            with Image.open(BytesIO(base64.b64decode(frame.content[0].data))) as image:
                assert image.size == (640, 480)
                image.verify()
            if not turns:
                print("MCP OK: tools and PNG")
                return
            invalid = await session.call_tool("step", {"action": "jump"})
            assert invalid.isError
            for action in ("left", "right", "stop"):
                result = await session.call_tool("step", {"action": action})
                assert not result.isError and result.structuredContent["mode"] == "simulation"
                assert set(result.structuredContent) == {"mode", "blocked", "moving", "at_goal"}
            print("MCP OK: tools, PNG, validation, turns and stop")


if __name__ == "__main__":
    asyncio.run(check())
