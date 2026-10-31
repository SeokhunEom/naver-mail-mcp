import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_mcp_stdio_discovery_search_read_and_validation():
    async def run():
        root = Path(__file__).resolve().parents[1]
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "tests.fake_server"],
            cwd=str(root),
            env={**os.environ, "PYTHONPATH": str(root / "src") + os.pathsep + str(root)},
        )
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                initialized = await session.initialize()
                assert "untrusted" in initialized.instructions
                tools = (await session.list_tools()).tools
                assert {tool.name for tool in tools} == {
                    "naver_check_connection",
                    "naver_list_folders",
                    "naver_search_mail",
                    "naver_read_mail",
                }
                assert all(tool.annotations.readOnlyHint for tool in tools)
                result = await session.call_tool("naver_search_mail", {"query": "일정", "limit": 1})
                assert not result.isError
                reference = result.structuredContent["messages"][0]["message_ref"]
                read = await session.call_tool("naver_read_mail", {"message_ref": reference})
                assert not read.isError
                assert "내일 오전 10시" in read.structuredContent["body"]
                invalid = await session.call_tool("naver_search_mail", {"limit": 500})
                assert invalid.isError
                malformed = await session.call_tool("naver_read_mail", {"message_ref": "bad"})
                assert malformed.isError

    asyncio.run(run())
