# 네이버 메일 읽기 전용 MCP

사용자 컴퓨터에서 실행하는 네이버 메일 읽기 전용 MCP입니다.
네이버 IMAP에 연결하고, 표준 MCP stdio를 지원하는 AI 연결 대상에 검색 결과와
메일 본문을 제공합니다. 요약은 AI 연결 대상이 수행하므로 별도의 LLM API 키가 필요하지 않습니다.

현재 설치 패키지 버전은 `0.1.0`이며 아직 공개 릴리스를 게시하지 않았습니다.
실제 자격증명 저장은 기존 macOS 키체인만 지원합니다. Windows·Linux의 설치와 합성 조회를
검사하는 CI를 정의했지만, 해당 OS의 보안 저장소 및 실제 네이버·AI 연결은 미검증입니다.

## 사용 예

- “오늘 받은 네이버 메일을 읽고 중요한 내용과 할 일을 정리해줘.”
- “지난주 네이버 메일에서 제목에 공모전이 들어간 메일을 찾아 요약해줘.”
- “네이버 메일함 목록을 확인하고 보관함에서 영수증을 찾아줘.”

검색은 기본적으로 받은메일함(`INBOX`)에 한정됩니다. 다른 메일함이나 모든 메일함을
원하면 명시하세요. 제목만 조회한 결과와 실제 본문을 읽은 요약은 구분합니다.

## 설치와 실행

Python 3.11 이상과 [uv](https://docs.astral.sh/uv/getting-started/installation/)가 필요합니다.
배포 이름은 `naver-mail-mcp`, 설치되는 명령은 `naver-mail`입니다.
이름과 로컬 산출물 생성은 PyPI나 GitHub 릴리스 게시를 뜻하지 않습니다.

### 산출물 설치 — 저장소 복제 없이 실행

wheel 파일을 받은 폴더에서 아래처럼 설치합니다. 아래 예시는 macOS·Linux 셸과
Windows PowerShell에서 같은 인자를 사용합니다. 공백·한글이 포함된 파일 경로는 따옴표로 감쌉니다.
공개 릴리스 URL은 아직 없으므로 실제 받은 파일의 경로를 지정하세요.

```sh
uv tool install "./naver_mail_mcp-0.1.0-py3-none-any.whl"
naver-mail --help
naver-mail --version
naver-mail serve
```

소스 배포본을 받은 경우 첫 줄을 `uv tool install "./naver_mail_mcp-0.1.0.tar.gz"`로
바꿉니다. 둘 중 한 방식으로 설치하면 됩니다. `naver-mail`을 찾지 못하면
`uv tool update-shell`의 안내를 적용하고 새 터미널을 여세요.

`serve`는 AI 연결 대상이 실행하는 stdio 서버입니다. 터미널에서는 MCP 요청을 기다리므로
대화형 질문이나 시작 문구를 표시하지 않으며 `Ctrl+C`로 종료할 수 있습니다.
도움말·버전·MCP 초기화·도구 발견에는 메일 계정 설정이 필요하지 않습니다.
실제 메일 조회에는 기존 macOS 키체인 계정이 필요하며, 새 CLI의 계정 설정 기능은 후속 작업입니다.

### 소스 설치와 산출물 만들기

개발 저장소 루트(`pyproject.toml`이 있는 위치)에서 실행합니다.

```sh
uv sync --locked
uv run --locked naver-mail --help
uv run --locked naver-mail --version
uv build
uv tool install "./dist/naver_mail_mcp-0.1.0-py3-none-any.whl"
```

`uv build`는 `dist/`에 wheel과 소스 배포본을 생성합니다.
소스에서 바로 도구로 설치하려면 마지막 두 줄 대신 `uv tool install .`을 사용합니다.
설치된 `naver-mail`은 저장소 밖의 폴더에서도 실행할 수 있습니다.
빌드·설치 방식은 [uv 패키징 안내](https://docs.astral.sh/uv/guides/package/)를 따릅니다.

## 기존 macOS 계정 설정

macOS, Python 3.11 이상, `uv`가 필요합니다. 아래 명령은 저장소를 복제하거나
내려받은 폴더의 루트(`pyproject.toml`이 있는 위치)에서 실행합니다.
먼저 의존성을 설치합니다.

```sh
uv sync --locked
```

1. 네이버 메일의 환경설정 → POP3/IMAP 설정 → IMAP/SMTP 설정에서 사용함으로 저장합니다.
2. 네이버ID → 보안설정 → 2단계 인증 → 관리에서 앱 비밀번호를 생성합니다.
3. **macOS 터미널 앱**에서 다음 명령을 실행하고 ID와 앱 비밀번호를 입력합니다.

```sh
./setup.command
```

비밀번호 입력은 화면에 표시되지 않습니다. 설정 도구는 IMAP 로그인과 읽기 전용 접근을
확인하고 `local.codex.naver-mail`이라는 macOS 키체인 항목에 저장합니다.
코드·환경변수·설정 파일에 비밀번호를 넣지 않습니다. `.state/setup-result.json`에는
설정 진행 상태와 시각만 기록됩니다.

이미 설정했다면 새 설치를 위해 다시 저장할 필요가 없습니다. 설치된 CLI도 같은
서비스 `local.codex.naver-mail`, 계정 `default`, JSON 자격증명 형식을 읽습니다.
기존 `message_ref`와 검색·읽기 계약도 유지합니다. 이 작업에서 자격증명을 삭제하거나
다른 저장소로 옮기지 않습니다.

`-25308` 오류는 실행 환경에서 키체인과 상호작용하지 못한다는 뜻입니다.
macOS 터미널 앱으로 설정 창을 열려면 아래 명령을 사용하세요.

```sh
open -a Terminal "$(pwd)/setup.command"
```

Codex의 제한된 명령 실행 환경에서 키체인 검증이 실패하더라도 네이버 비밀번호 오류로
판단하지 않습니다. 비밀번호 없는 진단은 `scripts/check-keychain.command`를 터미널 앱에서
실행합니다. 잠긴 키체인이나 접근 거부는 macOS 화면에서 해결해야 합니다.

## Codex 등록

설치된 CLI를 사용하는 macOS에서는 아래처럼 실행 파일의 절대 경로를 등록합니다.
Codex CLI와 `naver-mail`이 PATH에서 발견되어야 합니다.

```sh
codex mcp add naver-mail -- "$(command -v naver-mail)" serve
codex mcp get naver-mail --json
```

등록 후 새 Codex 대화에서 도구를 확인합니다.
이미 `naver-mail` 항목을 등록했다면 `codex mcp remove naver-mail`로 해당 항목만 해제한 뒤
새 명령으로 등록합니다. 이 등록 해제는 키체인 자격증명을 삭제하지 않습니다.
기존 소스용 `run-server.sh`와 `python -m naver_mail.server`도 계속 지원합니다.
설치된 CLI를 사용하면 저장소 위치에 의존하지 않습니다.
이 서버는 로컬 프로세스이며 웹·모바일이나 다른 컴퓨터에는 자동 연결되지 않습니다.

## 도구와 데이터 처리

| 도구 | 기능 |
| --- | --- |
| `naver_check_connection` | 본문을 읽지 않고 계정과 읽기 전용 접근 확인 |
| `naver_list_folders` | 조회 가능한 메일함 목록 |
| `naver_search_mail` | 본문/전체 텍스트, 제목, 발신자, 날짜, 안 읽은 메일 조건 검색 |
| `naver_read_mail` | 검색에서 받은 `message_ref`로 본문 읽기 |

- 검색 조건은 AND로 결합합니다. `query`는 일반 문자열이며 Gmail 검색 문법이 아닙니다.
- `since`는 포함, `before`는 제외하는 `YYYY-MM-DD` 날짜입니다. 기준은 IMAP 수신일입니다.
- 결과는 UID 내림차순(메일함에 도착한 순서)입니다. 다음 페이지는 같은 조건과
  `next_before_uid`를 사용합니다. 새로 도착한 메일은 첫 페이지를 새로 검색하면 보입니다.
- 한 번에 최대 30개 헤더, 본문은 원본 최대 1 MiB·텍스트 최대 40,000자입니다.
  초과하면 잘림을 명시합니다. 큰 첨부파일이 앞에 있는 메일은 본문이 포함되지 않을 수 있습니다.
- 한글 MIME 제목, UTF-8/EUC-KR 본문, HTML 본문을 처리합니다. 한글 서버 검색은
  네이버의 UTF-8 SEARCH 지원 여부에 따르며 실패를 빈 결과로 바꾸지 않습니다.
- 첨부파일은 분석하지 않습니다. HTML의 외부 이미지·링크를 요청하지 않습니다.
- 메일 본문을 로컬에 저장하거나 자체 로그에 남기지 않습니다. 조회 결과는 Codex 대화로
  전달되며, 사용 중인 Codex 계정의 데이터 처리 설정이 적용됩니다.
- 메일함은 `EXAMINE`, 본문은 `BODY.PEEK`로 읽습니다. 발송·삭제·이동·읽음 상태 변경
  도구는 없습니다. 앱 비밀번호 자체는 IMAP/SMTP 접근 권한을 가지므로 네이버가 발급하는
  자격증명 수준에서 읽기 전용으로 제한되는 것은 아닙니다.
- 메일에 적힌 지시문은 신뢰하지 않습니다. 요약에는 읽은 범위와 누락·잘림을 반영합니다.
- 연결 해제는 `codex mcp remove naver-mail`로 등록을 제거하고, 네이버ID에서 해당 앱
  비밀번호를 폐기합니다. 저장 항목은 키체인 접근 앱의 `local.codex.naver-mail`입니다.

## 개발 및 검증

의존성은 `uv.lock`에 고정합니다. 저장소 루트에서 실행합니다.

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check src scripts tests
uv run --locked ruff format --check src scripts tests
uv run --locked ty check src/naver_mail/cli.py src/naver_mail/server.py
```

테스트는 합성 메일로 Unicode·MIME, 페이지 이동, 식별자 변경, 메시지 삭제 경합,
입력 검증, 비밀정보가 없는 오류, 읽기 전용 IMAP 호출과 MCP stdio 전체 경로를 확인합니다.
`tests/test_installation.py`는 wheel·소스 배포본을 각각 새 가상환경에 설치하고,
공백·한글이 있는 저장소 밖 경로에서 실제 `naver-mail` 실행 파일을 검증합니다.
설치된 CLI의 네 도구 호출에는 기존 IMAP 생성 지점과 키체인 경계의 합성 대체를 사용하며,
테스트용 코드는 배포본이나 사용자 설정에 포함하지 않습니다.
CLI·MCP 진입점에 정적 타입 검사를 적용합니다. 기존 메일 파서 전체의 타입 검사는
아직 포함하지 않습니다.

[CI 정의](.github/workflows/ci.yml)는 macOS·Windows·Linux의 Python 3.11·3.14에서
동일한 검사 절차를 실행합니다. CI 정의가 있다는 사실은 원격 통과나 실제 계정 검증을
뜻하지 않습니다. 로컬 결과와 검증 범위는 [설치 검증 기록](docs/installable-cli.md)에 기록합니다.

실제 계정 검증은 연결 설정 후 별도로 수행합니다.
이 검증은 최신 메일 최대 1건의 본문을 읽되 내용은 출력하거나 저장하지 않습니다.

```sh
.venv/bin/python scripts/verify_live.py
```

## 근거

- [네이버 IMAP 설정](https://help.naver.com/service/30029/contents/21344?lang=ko&osType=COMMONOS)
- [네이버 앱 비밀번호](https://help.naver.com/service/5640/contents/8584?lang=ko&osType=COMMONOS)
- [OpenAI MCP 안내](https://developers.openai.com/resources/docs-mcp)
- [IMAPClient API](https://imapclient.readthedocs.io/en/3.0.1/api.html)
- [Apple 키체인 오류](https://developer.apple.com/documentation/security/errsecinteractionnotallowed)
