"""Shared assertions against the public MCP contract, using synthetic messages."""

MAIL_TOOLS = {
    "naver_check_connection",
    "naver_list_folders",
    "naver_search_mail",
    "naver_read_mail",
    "naver_list_attachments",
    "naver_download_attachment",
}


async def assert_mail_tools(session, initialized):
    assert "untrusted" in initialized.instructions
    tools = (await session.list_tools()).tools
    assert {tool.name for tool in tools} == MAIL_TOOLS
    for tool in tools:
        download = tool.name == "naver_download_attachment"
        assert tool.annotations.readOnlyHint is (not download)
        if download:
            assert "로컬 파일" in tool.description
            assert tool.annotations.idempotentHint is False
    connection = await session.call_tool("naver_check_connection")
    assert not connection.isError
    assert connection.structuredContent["connected"]
    assert connection.structuredContent["read_only"]
    folders = await session.call_tool("naver_list_folders")
    assert not folders.isError
    scope = folders.structuredContent
    assert scope["scope_status"] == "server"
    assert scope["search_default"] == "all"
    assert {f["name"]: f["included_by_default"] for f in scope["folders"]} == {
        "INBOX": True,
        "보관함": True,
        "보낸메일함": True,
        "보관함/휴지통": True,
        "Spam": False,
        "삭제 & 보관 ": False,
    }
    explicit = await session.call_tool("naver_search_mail", {"folder": "삭제 & 보관 "})
    assert not explicit.isError
    assert explicit.structuredContent["folder"] == "삭제 & 보관 "
    result = await session.call_tool("naver_search_mail", {"query": "일정", "limit": 1})
    assert not result.isError
    first = result.structuredContent
    assert first["searched_folders"] == ["INBOX", "보관함", "보관함/휴지통", "보낸메일함"]
    assert first["excluded_folders"] == ["Spam", "삭제 & 보관 "]
    assert first["match_count"] == 12 and first["scope_complete"]
    assert first["messages"][0]["folder"] == "INBOX"
    continuation = {"cursor": first["next_cursor"], "query": "일정", "limit": 1}
    for changed in ({"query": "other"}, {"folder": "INBOX"}):
        mismatch = await session.call_tool("naver_search_mail", continuation | changed)
        assert mismatch.isError and mismatch.structuredContent["code"] == "cursor_mismatch"
    next_page = await session.call_tool("naver_search_mail", continuation)
    second = next_page.structuredContent
    assert second["messages"][0]["message_ref"] != first["messages"][0]["message_ref"]
    replay = await session.call_tool("naver_search_mail", continuation)
    assert replay.isError and replay.structuredContent["code"] == "cursor_expired"
    message = result.structuredContent["messages"][0]
    assert message["subject"] == "프로젝트 일정"
    assert message["unread"]
    reference = message["message_ref"]
    listed = await session.call_tool("naver_list_attachments", {"message_ref": reference})
    assert not listed.isError
    assert listed.structuredContent["attachments"] == []
    assert listed.structuredContent["has_attachments"] is False
    read = await session.call_tool("naver_read_mail", {"message_ref": reference})
    assert not read.isError
    assert "내일 오전 10시" in read.structuredContent["body"]
    assert not read.structuredContent["body_truncated"]
    invalid = await session.call_tool("naver_search_mail", {"limit": 500})
    assert invalid.isError
    malformed = await session.call_tool("naver_read_mail", {"message_ref": "bad"})
    assert malformed.isError

    search, read_tool = (
        next(t for t in tools if t.name == name)
        for name in ("naver_search_mail", "naver_read_mail")
    )
    limits = search.inputSchema["properties"]["limit"]
    assert (limits["default"], limits["maximum"]) == (20, 100)
    assert "recipient" in search.inputSchema["properties"]
    assert "messages" in search.outputSchema["required"]
    assert "body_truncated" in read_tool.outputSchema["required"]
    assert read_tool.inputSchema["properties"]["max_chars"]["maximum"] == 40000
    page = await session.call_tool(
        "naver_search_mail",
        {
            "folder": "보관함",
            "recipient": '김 "팀"',
            "limit": 100,
        },
    )
    assert page.structuredContent["folder"] == "보관함"
    assert page.structuredContent["limit"] == 100
    assert message["has_attachments"] is None
    assert (
        read.structuredContent["received_at"]
        == message["received_at"]
        == "2026-10-31T00:00:00+00:00"
    )
    assert read.structuredContent["max_chars"] == 20000
    assert read.structuredContent["max_raw_bytes"] == 1048576

    for arguments in (
        {"read_status": "read", "unread_only": True},
        {"limit": True},
        {"limit": "20"},
        {"limit": 101},
        {"recipient": "private\n"},
        {"unread_only": "false"},
        {"recipent": "private"},
        {"since": "2026-02-30"},
        {"since": "2026-10-01", "before": "2026-10-01"},
    ):
        rejected = await session.call_tool("naver_search_mail", arguments)
        assert rejected.isError and rejected.structuredContent["code"] == "invalid_input"
        assert "private" not in rejected.model_dump_json()
    assert malformed.structuredContent["code"] == "invalid_reference"

    legacy = await session.call_tool("naver_search_mail", {"before_uid": 1})
    assert legacy.isError and legacy.structuredContent["code"] == "invalid_input"
    for size in (999, 40001):
        rejected = await session.call_tool(
            "naver_read_mail",
            {
                "message_ref": reference,
                "max_chars": size,
            },
        )
        assert rejected.isError and rejected.structuredContent["code"] == "invalid_input"
    full = await session.call_tool(
        "naver_read_mail", {"message_ref": reference, "max_chars": 40000}
    )
    assert full.structuredContent["max_chars"] == 40000
