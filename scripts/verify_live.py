"""Verify a real MCP session; output only status/counts, never message content or credentials."""

import asyncio
import json
import re
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(command="/bin/sh", args=[str(root / "run-server.sh")])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            print(json.dumps({"discovered_tools": [tool.name for tool in tools.tools]}), flush=True)

            async def call(name, arguments=None):
                result = await session.call_tool(name, arguments or {})
                if result.isError:
                    # Server explicitly sanitizes operational errors.
                    detail = " ".join(c.text for c in result.content if c.type == "text")
                    raise RuntimeError(detail)
                return result.structuredContent

            status = await call("naver_check_connection")
            print(json.dumps(status), flush=True)
            folders = await call("naver_list_folders")
            print(json.dumps({"folder_count": len(folders["folders"])}), flush=True)
            found = await call("naver_search_mail", {"limit": 1, "unread_only": True})
            if not found["messages"]:
                found = await call("naver_search_mail", {"limit": 1})
            print(json.dumps({"matching_messages": found["match_count"]}), flush=True)
            if found["messages"]:
                mail = found["messages"][0]
                read = await call("naver_read_mail", {"message_ref": mail["message_ref"]})
                checked = await call("naver_search_mail", {"limit": 30})
                matching = [
                    item
                    for item in checked["messages"]
                    if item["message_ref"] == mail["message_ref"]
                ]
                print(
                    json.dumps(
                        {
                            "read_ok": True,
                            "body_chars": len(read["body"]),
                            "body_truncated": read["body_truncated"],
                            "was_unread": mail["unread"],
                            "unread_preserved": matching[0]["unread"] == mail["unread"]
                            if matching
                            else None,
                        }
                    ),
                    flush=True,
                )
            # Prefer a known Korean subject to verify matching, not just request acceptance.
            candidates = await call("naver_search_mail", {"limit": 30})
            known = next(
                (
                    item
                    for item in candidates["messages"]
                    if re.search(r"[가-힣]{2,}", item["subject"])
                ),
                None,
            )
            if known:
                term = re.search(r"[가-힣]{2,}", known["subject"]).group()[:20]
                korean = await call("naver_search_mail", {"subject": term, "limit": 30})
                assert any(m["message_ref"] == known["message_ref"] for m in korean["messages"])
            else:
                korean = await call("naver_search_mail", {"query": "안내", "limit": 1})
            print(
                json.dumps(
                    {
                        "korean_search_ok": True,
                        "korean_matches": korean["match_count"],
                        "known_korean_match_verified": known is not None,
                    }
                ),
                flush=True,
            )
            print("LIVE_MCP_CHECK_OK", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
