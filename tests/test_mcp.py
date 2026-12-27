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


async def inbox_references(session):
    await session.initialize()
    page = await session.call_tool("naver_search_mail", {"folder": "INBOX"})
    return [{"message_ref": m["message_ref"]} for m in page.structuredContent["messages"]]


def test_attachment_selection_independent_of_body(tmp_path):
    state = tmp_path / "state"
    state.write_text("attachments")

    async def run():
        async with session_for(str(state)) as session:
            args, other, *_ = await inbox_references(session)
            read = await session.call_tool("naver_read_mail", args)
            assert read.structuredContent["raw_truncated"]
            assert not read.structuredContent["attachments"]
            tool = "naver_list_attachments"
            result = await session.call_tool(tool, args)
            assert not result.isError, result
            assert result.structuredContent["has_attachments"]
            files = result.structuredContent["attachments"]
            assert [f["name"] for f in files] == [None, "한글.pdf", "한글.pdf"]
            assert [f["inline_image"] for f in files] == [True, False, False]
            assert [f["size_bytes"] for f in files] == [None, 3000000, None]
            assert [f["content_type"] for f in files] == [
                "image/png",
                "application/pdf",
                "application/pdf",
            ]
            assert len({f["attachment_ref"] for f in files}) == 3
            chosen = {"attachment_ref": files[2]["attachment_ref"]}
            selected = await session.call_tool(tool, args | chosen)
            assert selected.structuredContent["attachments"] == files[2:]
            for bad in (other | chosen, args | {"attachment_ref": "2"}):
                error = await session.call_tool(tool, bad)
                assert (
                    error.isError
                    and error.structuredContent["code"] == "invalid_attachment_reference"
                )
            again = await session.call_tool("naver_search_mail", {"folder": "INBOX"})
            assert again.structuredContent["messages"][0]["unread"]
            state.write_text("reused")
            stale = await session.call_tool(tool, args)
            assert stale.isError and stale.structuredContent["code"] == "stale_reference"

    asyncio.run(run())


def test_unknown_metadata_and_invalid_structure(tmp_path):
    state = tmp_path / "state"
    state.write_text("damaged")

    async def run():
        async with session_for(str(state)) as session:
            args = (await inbox_references(session))[0]
            tool = "naver_list_attachments"
            invalid = await session.call_tool(tool, {"message_ref": "bad"})
            assert invalid.isError and invalid.structuredContent["code"] == "invalid_reference"
            result = await session.call_tool(tool, args)
            assert not result.isError
            (file,) = result.structuredContent["attachments"]
            assert file["name"] is None and file["decoding_warning"]
            assert file["size_bytes"] is None
            state.write_text("bad_names")
            damaged = await session.call_tool(tool, args)
            files = damaged.structuredContent["attachments"]
            assert len(files) == 4
            assert all(f["name"] is None and f["decoding_warning"] for f in files)
            state.write_text("multipart_file")
            multipart = await session.call_tool(tool, args)
            (letter,) = multipart.structuredContent["attachments"]
            assert letter["name"] == "letter.mime"
            assert letter["content_type"] == "multipart/alternative"
            assert letter["size_bytes"] is None
            state.write_text("broken")
            broken = await session.call_tool(tool, args)
            assert broken.isError and broken.structuredContent["code"] == "invalid_structure"
            assert "has_attachments" not in broken.structuredContent

    asyncio.run(run())
