import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.mcp_contract import assert_mail_tools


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
                await assert_mail_tools(session, await session.initialize())

    asyncio.run(run())
