"""Render manual registration instructions without inspecting host settings."""

import json
import os
import re
import shlex
import sys
from pathlib import Path

from .errors import MailError


def installed_command() -> str:
    # Keep the public launcher path across upgrades. uv strips .exe from argv[0].
    path = Path(sys.argv[0]).absolute()
    if os.name == "nt" and not path.suffix:
        path = path.with_suffix(".exe")
    if (
        not path.is_file()
        or path.suffix == ".py"
        or not os.access(path, os.X_OK)
        or any(re.fullmatch(r"archive-v[0-9]+", part) for part in path.resolve().parts)
    ):
        raise MailError("uv tool install로 설치한 naver-mail에서 다시 실행하세요.")
    return str(path)


def connection_guide(client: str) -> str:
    command = installed_command()
    return f"""설정 생성됨 (개인용 stdio). 아직 적용하거나 연결을 확인하지 않았습니다.
기존 항목을 보존하세요. naver-mail이 이미 있으면 연결을 확인하거나 다른 이름을
선택해 등록부터 해제까지 같은 이름을 쓰세요. 개인 경로는 프로젝트에 공유하지 마세요.

기본 인자 serve는 OS 보안 저장소를 사용합니다. 환경변수 방식을 직접 선택한 경우에만
serve 뒤에 별도 인자 --env를 추가하세요. GUI 앱은 터미널 환경을 상속하지 않을 수 있습니다.
앱이 서버에 NAVER_MAIL_USERNAME과 NAVER_MAIL_APP_PASSWORD를 모두 전달해야 합니다.
값은 채팅, 명령, 설정 파일에 적지 마세요. 안전하게 전달할 수 없으면 기본 방식을 쓰세요.

{GUIDES[client](command)}"""


def generic(command: str) -> str:
    server = {"command": command, "args": ["serve"]}
    system = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, "Linux")
    data = json.dumps({"transport": "stdio", **server}, ensure_ascii=False, indent=2)
    return f"""아래 프롬프트의 [앱 이름]을 바꾸세요. 경로에 사용자 이름이 포함될 수 있습니다.

[앱 이름]에서 {system} 환경의 로컬 stdio MCP를 지원하는지, 등록 방법은
무엇인지 최신 공식 문서로 확인해 주세요. 지원하지 않거나 확인할 수 없으면
한계를 설명하고 설정을 지어내지 마세요. 아래 JSON은 실행 정보이며 앱 설정이 아닙니다.
```json
{data}
```
경로와 인자를 그대로 사용해 개인용 설정이나 명령과 한국어 안내만 출력해 주세요.
명령을 실행하지 말고 파일을 변경하지 마세요. 비밀번호나 토큰을 요청하거나 넣지 마세요.
기존 항목 보존, 이름 충돌 처리, 적용 위치와 범위, 직접 적용 후 재시작과 연결 확인,
같은 범위에서 이 항목만 해제하는 방법을 설명해 주세요."""


def claude_desktop(command: str) -> str:
    server = {"command": command, "args": ["serve"]}
    config = json.dumps({"mcpServers": {"naver-mail": server}}, ensure_ascii=False, indent=2)
    return f"""Claude Desktop 사용자 설정 파일 위치
macOS   ~/Library/Application Support/Claude/claude_desktop_config.json
Windows %APPDATA%\\Claude\\claude_desktop_config.json
Linux   ~/.config/Claude/claude_desktop_config.json

파일이 없으면 아래 JSON으로 만들고, 기존 파일에는 mcpServers 안에
naver-mail 항목만 직접 추가하세요. mcpServers가 없으면 해당 키도 추가하세요.
```json
{config}
```
앱을 완전히 종료하고 재시작한 뒤 + → Connectors에서 서버와 도구를 확인하세요.
해제하려면 같은 파일의 mcpServers에서 추가한 항목만 삭제하고 재시작하세요."""


def shell_command(command: str) -> tuple[str, str]:
    if os.name == "nt":
        shell = "PowerShell"
        quoted = "'" + re.sub("['‘’‚‛]", lambda m: m[0] * 2, command) + "'"
    else:
        shell = "POSIX 셸"
        quoted = shlex.quote(command)

    return shell, quoted


def codex(command: str) -> str:
    shell, quoted = shell_command(command)
    # JSON basic string escapes also work in TOML, except for raw DEL.
    literal = json.dumps(command, ensure_ascii=False).replace("\x7f", "\\u007f")
    return f"""Codex 사용자 설정은 ~/.codex/config.toml입니다.
CODEX_HOME을 지정했다면 그 폴더의 config.toml을 사용하세요.
프로젝트 공유용 .codex/config.toml과 구분하세요.
아래 두 방법 중 하나만 직접 적용하세요.

1. {shell}에서 등록
codex mcp add naver-mail -- {quoted} serve

2. 사용자 설정에 다음 내용을 추가 (환경변수 방식은 env_vars에 두 변수 이름도 추가)
```toml
[mcp_servers.naver-mail]
command = {literal}
args = ["serve"]
```
codex mcp get naver-mail로 등록을 확인하고 Codex를 재시작하세요.
새 대화에서 /mcp로 서버와 도구를 확인하세요.
나중에 해제할 때만 같은 CODEX_HOME에서 아래 명령을 실행하고 재시작하세요.
codex mcp remove naver-mail"""


def claude_code(command: str) -> str:
    shell, quoted = shell_command(command)
    return f"""Claude Code의 user는 모든 프로젝트에서 쓰는 개인 설정(~/.claude.json)입니다.
local은 같은 파일에서 현재 프로젝트에만 적용되는 개인 설정이고,
project는 팀과 공유하는 프로젝트의 .mcp.json에 저장됩니다.

{shell}에서 직접 등록
claude mcp add --transport stdio --scope user naver-mail -- {quoted} serve

Claude Code를 재시작하고 /mcp에서 서버 연결 상태와 도구를 확인하세요.
나중에 해제할 때만 아래 명령을 실행하고 재시작하세요.
claude mcp remove --scope user naver-mail
현재 프로젝트에서만 쓰려면 해당 폴더에서 등록과 해제 모두 user 대신 local을 쓰세요.
project는 팀 공유가 가능한 실행 경로를 별도로 준비한 경우에만 사용하세요.
이미 project로 등록했다면 해당 폴더에서 해제할 때도 --scope project를 쓰세요."""


GUIDES = {
    "codex": codex,
    "claude-code": claude_code,
    "claude-desktop": claude_desktop,
    "generic": generic,
}
