"""Installed command-line interface for the local MCP server."""

import argparse
import sys
from importlib.metadata import version


def main() -> None:
    description = "네이버 메일 읽기 전용 MCP"
    serve_help = "표준 입출력(stdio)으로 MCP 서버 실행"
    # Redirected Windows stdout may use a code page without Korean characters.
    try:
        (description + serve_help).encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:
        description = "Read-only Naver Mail MCP"
        serve_help = "Run the MCP server over stdio"

    parser = argparse.ArgumentParser(prog="naver-mail", description=description)
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('naver-mail-mcp')}"
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help=serve_help)
    args = parser.parse_args()
    if args.command == "serve":
        from .server import main as serve

        serve()
    else:
        parser.print_help()
