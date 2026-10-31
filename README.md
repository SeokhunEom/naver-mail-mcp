# 네이버 메일 읽기 전용 MCP

macOS에서 실행하는 네이버 메일 읽기 전용 MCP의 초안입니다.
네이버 IMAP에 연결하고, Codex에 검색 결과와 메일 본문을 제공합니다.
요약은 Codex가 수행하므로 별도의 OpenAI API 키가 필요하지 않습니다.

## 사용 예

- “오늘 받은 네이버 메일을 읽고 중요한 내용과 할 일을 정리해줘.”
- “지난주 네이버 메일에서 제목에 공모전이 들어간 메일을 찾아 요약해줘.”
- “네이버 메일함 목록을 확인하고 보관함에서 영수증을 찾아줘.”

검색은 기본적으로 받은메일함(`INBOX`)에 한정됩니다. 다른 메일함이나 모든 메일함을
원하면 명시하세요. 제목만 조회한 결과와 실제 본문을 읽은 요약은 구분합니다.

## 최초 설정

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

`-25308` 오류는 실행 환경에서 키체인과 상호작용하지 못한다는 뜻입니다.
macOS 터미널 앱으로 설정 창을 열려면 아래 명령을 사용하세요.

```sh
open -a Terminal "$(pwd)/setup.command"
```

Codex의 제한된 명령 실행 환경에서 키체인 검증이 실패하더라도 네이버 비밀번호 오류로
판단하지 않습니다. 비밀번호 없는 진단은 `scripts/check-keychain.command`를 터미널 앱에서
실행합니다. 잠긴 키체인이나 접근 거부는 macOS 화면에서 해결해야 합니다.

## Codex 등록

Codex CLI가 설치된 상태에서 저장소 루트에서 실행합니다.
`$(pwd)`는 현재 저장소의 경로로 확장되어 등록됩니다.

```sh
codex mcp add naver-mail -- /bin/sh "$(pwd)/run-server.sh"
codex mcp get naver-mail --json
```

등록 후 새 Codex 대화에서 도구를 확인합니다.
저장소를 다른 폴더로 옮기면 기존 등록을 `codex mcp remove naver-mail`로 제거하고
새 위치에서 다시 등록합니다.
이 서버는 로컬 macOS 프로세스입니다. 웹·모바일이나 다른 컴퓨터에는 자동 연결되지 않습니다.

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
.venv/bin/pytest -q
.venv/bin/ruff check src scripts tests
.venv/bin/ruff format --check src scripts tests
```

테스트는 합성 메일로 Unicode·MIME, 페이지 이동, 식별자 변경, 메시지 삭제 경합,
입력 검증, 비밀정보가 없는 오류, 읽기 전용 IMAP 호출과 MCP stdio 전체 경로를 확인합니다.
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
