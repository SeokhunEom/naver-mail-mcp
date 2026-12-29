import asyncio
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.fakes import network_marker
from tests.mcp_contract import assert_mail_tools


@asynccontextmanager
async def session_for(*args, env=None, requests=None, errlog=sys.stderr):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "tests.fake_server", *args],
        cwd=str(root),
        env={**os.environ, **(env or {}), "PYTHONPATH": str(root / "src") + os.pathsep + str(root)},
    )
    async with stdio_client(params, errlog=errlog) as (reader, writer):
        if requests is not None:
            send = writer.send

            async def capture(message):
                request = message.message.root
                if getattr(request, "method", None) == "tools/call":
                    requests.append(request.id)
                await send(message)

            writer.send = capture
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
            assert "https://example.invalid/large-file" in read.structuredContent["body"]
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
    assert not network_marker(state).exists()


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


def download_env(tmp_path, folder, limit=None):
    home = str(tmp_path.resolve())
    env = dict(os.environ, HOME=home, USERPROFILE=home, APPDATA=home, XDG_CONFIG_HOME=home)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "naver_mail.cli",
            "config",
            "downloads",
            "--folder",
            str(folder),
            *(["--max-mib", str(limit)] if limit is not None else []),
        ],
        env=env,
        check=True,
    )
    return env


def test_download_selected_file(tmp_path):
    state = tmp_path / "state"
    state.write_text("attachments")
    folder = tmp_path.resolve() / "다운로드"

    async def run():
        async with session_for(str(state), env=download_env(tmp_path, folder)) as session:
            args, other, *_ = await inbox_references(session)
            result = await session.call_tool("naver_list_attachments", args)
            chosen = {
                "attachment_ref": result.structuredContent["attachments"][2]["attachment_ref"]
            }
            tool = "naver_download_attachment"
            for bad in [
                args | chosen | {"path": "bad"},
                other | chosen,
                args | {"attachment_ref": "https://example.invalid"},
            ]:
                assert (await session.call_tool(tool, bad)).isError
            assert not folder.exists()
            result = await session.call_tool(tool, args | chosen)
            assert not result.isError, result
            assert result.structuredContent == {
                "path": str(folder / "한글.pdf"),
                "original_name": "한글.pdf",
                "saved_name": "한글.pdf",
                "size_bytes": 6,
                "content_type": "application/pdf",
                "untrusted_content": True,
            }
            assert (folder / "한글.pdf").read_bytes() == b"Hello\x00"
            state.write_text("reused")
            stale = await session.call_tool(tool, args | chosen)
            assert stale.structuredContent["code"] == "stale_reference"

    asyncio.run(run())
    assert not network_marker(state).exists()


async def download(session, args, state, payload, *, encoding="BINARY", size=None, name="a.pdf"):
    import base64
    import json

    state.write_text(
        json.dumps(
            dict(
                encoding=encoding,
                size=len(payload) if size is None else size,
                name=name,
                payload=base64.b64encode(payload).decode(),
            )
        )
    )
    listing = await session.call_tool("naver_list_attachments", args)
    (file,) = listing.structuredContent["attachments"]
    return await session.call_tool(
        "naver_download_attachment", args | {"attachment_ref": file["attachment_ref"]}
    )


def test_download_limits_and_decoding(tmp_path):
    state = tmp_path / "state"
    state.write_text("attachments")
    folder = tmp_path.resolve() / "files"

    async def run():
        async with session_for(str(state), env=download_env(tmp_path, folder, 1)) as session:
            args, *_ = await inbox_references(session)
            for encoding, data, size, code in [
                ("BINARY", b"x", 1048577, "attachment_too_large"),
                ("BASE64", b"x", 38000000, "attachment_too_large"),
                ("BINARY", b"x" * 1048577, "NIL", "attachment_too_large"),
                ("BINARY", b"x" * 1048577, 1, "attachment_too_large"),
                ("BINARY", b"x", 2, "download_incomplete"),
                ("BASE64", b"QUJDRA==", 6, "download_incomplete"),
                ("BASE64", b"QQ==\r\n", 8, "download_incomplete"),
                ("BINARY", b"ab\r\n", 2, "download_incomplete"),
                ("BASE64", b"AA==!!", None, "decode_failed"),
                ("QUOTED-PRINTABLE", b"=ZZ", None, "decode_failed"),
                ("UNKNOWN", b"x", None, "decode_failed"),
            ]:
                result = await download(session, args, state, data, encoding=encoding, size=size)
                assert result.isError and result.structuredContent["code"] == code, result
                assert not list(folder.glob("*"))
            # Naver can omit the final CRLF from the BODYSTRUCTURE octet count.
            result = await download(session, args, state, b"QQ==\r\n", encoding="BASE64", size=4)
            assert not result.isError, result
            assert Path(result.structuredContent["path"]).read_bytes() == b"A"
            # The last fetch can be empty or contain just the LF.
            groups = 1048576 // 4 - 1
            for padding in (0, 1):
                wire = b"QUJD" * groups + b" " * (2 + padding) + b"\r\n"
                result = await download(
                    session, args, state, wire, encoding="BASE64", size=len(wire) - 2
                )
                assert not result.isError, result
                assert Path(result.structuredContent["path"]).read_bytes() == b"ABC" * groups
            data = b"A" * 1048576
            result = await download(session, args, state, data)
            assert not result.isError, result
            assert Path(result.structuredContent["path"]).read_bytes() == data
            qp = await download(
                session, args, state, b"=FF=\r\n=00", encoding="QUOTED-PRINTABLE", name="qp"
            )
            assert Path(qp.structuredContent["path"]).read_bytes() == b"\xff\x00"

    asyncio.run(run())


def test_download_containment_and_concurrency(tmp_path):
    state = tmp_path / "state"
    state.write_text("attachments")
    folder = tmp_path.resolve() / "files"
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    folder.mkdir()
    existing = folder / "한글.pdf"
    existing.write_bytes(b"existing")

    async def run():
        async with session_for(str(state), env=download_env(tmp_path, folder)) as session:
            args, *_ = await inbox_references(session)
            listing = await session.call_tool("naver_list_attachments", args)
            ref = listing.structuredContent["attachments"][2]["attachment_ref"]
            results = await asyncio.gather(
                *[
                    session.call_tool("naver_download_attachment", args | {"attachment_ref": ref})
                    for _ in range(4)
                ]
            )
            assert all(not r.isError for r in results), results
            paths = {Path(r.structuredContent["path"]) for r in results}
            assert len(paths) == 4
            assert all(p.parent == folder and p.read_bytes() == b"Hello\0" for p in paths)
            assert existing.read_bytes() == b"existing"
            for name in ["../escape", "/absolute", "NUL.txt", "COM1", "C:bad", ".."]:
                result = await download(session, args, state, b"safe", name=name)
                assert not result.isError, result
                path = Path(result.structuredContent["path"])
                assert path.parent == folder and path.name != name and path.read_bytes() == b"safe"
            assert not list(folder.glob("*.part"))
            if os.name == "nt":
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(folder / "link"), str(outside)], check=True
                )
            else:
                (folder / "link").symlink_to(outside, target_is_directory=True)
            download_env(tmp_path, folder / "link" / "sub")
            error = await download(session, args, state, b"safe")
            assert error.isError and error.structuredContent["code"] == "save_failed"
            assert not list(outside.iterdir())

    asyncio.run(run())


def test_download_interruption_and_cleanup(tmp_path):
    state = tmp_path / "state"
    state.write_text("attachments")
    folder = tmp_path.resolve() / "files"
    folder.mkdir()
    existing = folder / ".naver-existing.part"
    existing.write_bytes(b"existing")

    async def run():
        async with session_for(str(state), env=download_env(tmp_path, folder)) as session:
            args, *_ = await inbox_references(session)
            listing = await session.call_tool("naver_list_attachments", args)
            args.update(
                attachment_ref=listing.structuredContent["attachments"][2]["attachment_ref"]
            )
            for scenario, expected in [
                ("interrupted", "connect_failed"),
                ("disk_full", "save_failed"),
                ("permission", "save_failed"),
                ("short_download", "download_timeout"),
                ("cleanup", "cleanup_failed"),
            ]:
                state.write_text(scenario)
                await session.call_tool("naver_check_connection")
                result = await session.call_tool("naver_download_attachment", args)
                assert result.isError and result.structuredContent["code"] == expected, result
                if scenario == "short_download":
                    await asyncio.sleep(0.7)
                if scenario == "cleanup":
                    (left,) = set(folder.iterdir()) - {existing}
                    assert (
                        left.suffix == ".part" and left.name in result.structuredContent["message"]
                    )
                else:
                    assert list(folder.iterdir()) == [existing]
                assert existing.read_bytes() == b"existing"

    asyncio.run(run())


def test_cancel_in_progress_download(tmp_path):
    from mcp import McpError, types

    state = tmp_path / "state"
    state.write_text("attachments")
    folder = tmp_path.resolve() / "files"
    requests = []

    async def run():
        env = download_env(tmp_path, folder)
        async with session_for(str(state), env=env, requests=requests) as session:
            args, *_ = await inbox_references(session)
            listing = await session.call_tool("naver_list_attachments", args)
            args.update(
                attachment_ref=listing.structuredContent["attachments"][2]["attachment_ref"]
            )
            state.write_text("cancel_download")
            task = asyncio.create_task(session.call_tool("naver_download_attachment", args))
            async with asyncio.timeout(5):
                while not list(folder.glob("*.part")):
                    await asyncio.sleep(0.01)
            await session.send_notification(
                types.ClientNotification(
                    types.CancelledNotification(
                        params=types.CancelledNotificationParams(requestId=requests[-1])
                    )
                )
            )
            try:
                result = await task
                assert result.isError
            except McpError as exc:
                assert "cancel" in str(exc).lower()
            await asyncio.sleep(0.8)
            assert not list(folder.iterdir())

    asyncio.run(run())


def test_download_default_limit_with_wrapped_base64(tmp_path):
    state = tmp_path / "state"
    state.write_text("maximum")
    folder = tmp_path.resolve() / "files"

    async def run():
        async with session_for(str(state), env=download_env(tmp_path, folder)) as session:
            args, *_ = await inbox_references(session)
            listing = await session.call_tool("naver_list_attachments", args)
            args.update(
                attachment_ref=listing.structuredContent["attachments"][0]["attachment_ref"]
            )
            result = await session.call_tool("naver_download_attachment", args)
            assert not result.isError, result
            assert result.structuredContent["original_name"] is None
            assert result.structuredContent["size_bytes"] == 26214400
            assert Path(result.structuredContent["path"]).read_bytes() == b"Q" * 26214400
            assert len(str(result.content)) < 4096
            page = await session.call_tool("naver_search_mail", {"folder": "INBOX"})
            assert all(item["unread"] for item in page.structuredContent["messages"])

    asyncio.run(run())


def test_download_reports_late_cleanup_failure(tmp_path):
    state = tmp_path / "state"
    state.write_text("attachments")
    folder = tmp_path.resolve() / "files"
    log = tmp_path / "stderr"

    async def run(errlog):
        env = download_env(tmp_path, folder)
        async with session_for(str(state), env=env, errlog=errlog) as session:
            args, *_ = await inbox_references(session)
            listing = await session.call_tool("naver_list_attachments", args)
            args.update(
                attachment_ref=listing.structuredContent["attachments"][2]["attachment_ref"]
            )
            state.write_text("late_cleanup")
            await session.call_tool("naver_check_connection")
            result = await session.call_tool("naver_download_attachment", args)
            assert result.isError and result.structuredContent["code"] == "download_timeout"
            await asyncio.sleep(1)
            (temp,) = folder.iterdir()
            assert temp.suffix == ".part" and temp.name in result.structuredContent["message"]
            assert b"cleanup_failed" in log.read_bytes() and temp.name.encode() in log.read_bytes()
            if os.name != "nt":
                state.write_text("after_link")
                await session.call_tool("naver_check_connection")
                result = await session.call_tool("naver_download_attachment", args)
                assert result.isError and result.structuredContent["code"] == "cleanup_failed"
                assert "한글.pdf" in result.structuredContent["message"]
                assert (folder / "한글.pdf").read_bytes() == b"Hello\0"

    with log.open("w") as errlog:
        asyncio.run(run(errlog))
