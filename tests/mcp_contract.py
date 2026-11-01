"""Shared assertions against the public MCP contract, using synthetic messages."""


async def assert_mail_tools(session, initialized):
    assert "untrusted" in initialized.instructions
    tools = (await session.list_tools()).tools
    assert {tool.name for tool in tools} == {
        "naver_check_connection",
        "naver_list_folders",
        "naver_search_mail",
        "naver_read_mail",
    }
    assert all(tool.annotations.readOnlyHint for tool in tools)
    connection = await session.call_tool("naver_check_connection")
    assert not connection.isError
    assert connection.structuredContent["connected"]
    assert connection.structuredContent["read_only"]
    folders = await session.call_tool("naver_list_folders")
    assert not folders.isError
    assert folders.structuredContent["folders"] == [{"name": "INBOX"}, {"name": "보관함"}]
    result = await session.call_tool("naver_search_mail", {"query": "일정", "limit": 1})
    assert not result.isError
    message = result.structuredContent["messages"][0]
    assert message["subject"] == "프로젝트 일정"
    assert message["unread"]
    reference = message["message_ref"]
    read = await session.call_tool("naver_read_mail", {"message_ref": reference})
    assert not read.isError
    assert "내일 오전 10시" in read.structuredContent["body"]
    assert not read.structuredContent["body_truncated"]
    invalid = await session.call_tool("naver_search_mail", {"limit": 500})
    assert invalid.isError
    malformed = await session.call_tool("naver_read_mail", {"message_ref": "bad"})
    assert malformed.isError
