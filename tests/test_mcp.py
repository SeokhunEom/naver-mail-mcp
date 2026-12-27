import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.mcp_contract import assert_mail_tools


@asynccontextmanager
async def session_for(*args):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "tests.fake_server", *args],
        cwd=str(root),
        env={**os.environ, "PYTHONPATH": str(root / "src") + os.pathsep + str(root)},
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            yield session


def test_mcp_stdio_discovery_search_read_and_validation():
    async def run():
        async with session_for() as session:
            await assert_mail_tools(session, await session.initialize())

    asyncio.run(run())


def test_changing_mailboxes_and_partial_pages(tmp_path):
    state = tmp_path / "state"
    state.write_text("")

    async def run():
        async with session_for(str(state)) as session:
            await session.initialize()

            async def search(**args):
                result = await session.call_tool("naver_search_mail", args)
                assert "sensitive" not in result.model_dump_json()
                return result.structuredContent

            first = await search(limit=2)
            assert first["failed_folders"] == {"보관함": "search_failed"}
            assert not first["scope_complete"] and first["has_more"]
            assert [m["folder"] for m in first["messages"]] == ["보낸메일함", "INBOX"]
            cursor = first["next_cursor"]
            for change in ("account", "renamed"):
                state.write_text(change)
                assert (await search(limit=2, cursor=cursor))["code"] == "cursor_mismatch"
            state.write_text("changed")
            second = await search(limit=2, cursor=cursor)
            assert second["skipped_disappeared"] == 1
            assert len(second["messages"]) == 1 and second["messages"][0]["unread"]
            assert second["messages"][0]["message_ref"] != first["messages"][1]["message_ref"]
            state.write_text("reused")
            third = await search(limit=2, cursor=second["next_cursor"])
            assert not third["messages"]
            assert third["failed_folders"]["보관함/휴지통"] == "stale_reference"
            assert third["failed_folders"]["보관함"] == "search_failed"
            fourth = await search(limit=2, cursor=third["next_cursor"])
            last = await search(limit=2, cursor=fourth["next_cursor"])
            assert not last["has_more"] and not last["scope_complete"]
            state.write_text("ambiguous")
            assert (await search())["code"] == "confirmation_required"
            assert (await search(folder="INBOX"))["scope_complete"]
            state.write_text("timeout")
            assert (await search())["failed_folders"]["INBOX"] == "timeout"
            state.write_text("")
            inbox = await search(folder="INBOX", limit=1)
            state.write_text("replacement")
            replaced = await search(folder="INBOX", limit=1, cursor=inbox["next_cursor"])
            assert not replaced["messages"]
            assert replaced["failed_folders"] == {"INBOX": "stale_reference"}
            state.write_text("short_next")
            pending = (await search(folder="INBOX", limit=1))["next_cursor"]
            state.write_text("slow")
            args = {"folder": "INBOX", "limit": 1, "cursor": pending}
            assert (await search(**args))["code"] == "search_timeout"
            state.write_text("")
            for _ in range(30):
                await asyncio.sleep(0.1)
                retry = await search(**args)
                if retry.get("code") != "search_busy":
                    break
            assert retry["messages"] and retry["scope_complete"]
            state.write_text("expired")
            args["cursor"] = retry["next_cursor"]
            assert (await search(**args))["code"] == "cursor_expired"
            state.write_text("budget")
            bounded = await search(limit=1)
            assert "box9" in bounded["limited_folders"]
            assert bounded["failed_folders"]["INBOX"] == "search_failed"
            state.write_text("large")
            capped = await search(folder="INBOX", limit=1)
            assert capped["limited_folders"] == ["INBOX"]
            assert not capped["scope_complete"] and capped["match_count"] == 500
            state.write_text("")
            tokens = [(await search(limit=1))["next_cursor"] for _ in range(9)]
            assert (await search(limit=1, cursor=tokens[0]))["code"] == "cursor_expired"

    asyncio.run(run())
