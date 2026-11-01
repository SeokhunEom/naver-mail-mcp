# 설치 가능한 CLI 검증

## 확정한 인터페이스

- 배포 이름: `naver-mail-mcp` (기존 이름 유지)
- CLI: `naver-mail --help`, `naver-mail --version`, `naver-mail serve`
- 패키지 버전: `0.1.0` (기존 버전 유지, 원격 게시 없음)
- 배포 형식: wheel 및 소스 배포본, Python 3.11 이상
- 기존 진입점: `run-server.sh`, `python -m naver_mail.server` 유지
- 자격증명: macOS 키체인 `local.codex.naver-mail` / `default` 및 기존 JSON 유지
- 메시지 참조: 기존 계정·메일함·UIDVALIDITY·UID·헤더 지문 형식 유지

## 자동 검사 범위

`tests/test_installation.py`가 실제로 빌드한 wheel과 소스 배포본을 각각 독립된 가상환경에
설치합니다. 설치 위치와 작업 디렉터리에 공백·한글을 사용하며, 작업 디렉터리는 저장소 밖입니다.
소스 디렉터리를 `PYTHONPATH`에 추가하지 않고 설치된 `naver-mail`을 실행합니다.

도움말·버전과 계정 설정 없는 MCP 초기화·도구 발견을 확인합니다. 합성 조회에는
테스트 프로세스의 `sitecustomize`로 기존 IMAP 생성 지점과 키체인 경계만 대체합니다.
생산 CLI·서버·자격증명 디코딩·메시지 참조 생성과 검증은 그대로 실행합니다.
MCP 초기화 후 대체 완료 표시가 없으면 메일 도구를 호출하기 전에 검사를 중단합니다.
이 대체 코드는 배포본이나 사용자 설정에 포함하지 않습니다.

네 도구의 연결 확인·메일함 목록·한글 검색·본문 읽기·잘못된 입력을 표준 MCP 클라이언트로
호출합니다. 읽기 전용 IMAP 선택과 `BODY.PEEK`, TLS 설정은 합성 IMAP 경계에서 검사합니다.
서버 stderr와 MCP 전송 파싱 오류도 검사하여 일반 텍스트가 stdout을 오염시키는 회귀를 잡습니다.
기존 한글 명령 직렬화·읽기 전용·메시지 식별 회귀는 기존 테스트에서 유지합니다.

정적 타입 검사는 이번에 변경한 CLI·MCP 진입점에 적용합니다.
전체 소스 검사에는 기존 MIME 파서의 `get_payload(decode=True)` 반환형에 대한
`unresolved-attribute` 진단 두 건이 있어, 전체 소스 타입 검사를 통과했다고 표시하지 않습니다.

## 실행 근거와 한계

2026-11-01 로컬 macOS arm64에서 다음 결과를 확인했습니다.

| 검사 | 결과 |
| --- | --- |
| Python 3.14.10 전체 테스트 | 50 passed |
| Python 3.11.18 wheel·소스 배포본 설치 테스트 | 6 passed |
| Ruff lint / format | 통과 / 18개 파일 통과 |
| CLI·MCP 진입점 ty 검사 | 통과 |
| `uv build` | wheel·소스 배포본 생성 성공 |
| 격리된 `uv tool install` 후 저장소 밖 도움말·버전 | 성공 (`naver-mail 0.1.0`) |
| 두 배포본 내용 확인 | 테스트 코드·로컬 상태·개발 가상환경·캐시 없음 |
| 독립 코드 리뷰 | Standards 0건, Spec 0건 |

TDD에서는 설치 명령이 없는 실패를 먼저 확인한 뒤 패키징·도움말·버전을 구현했고,
MCP 대신 도움말이 출력되어 초기화가 실패하는 검사를 확인한 뒤 `serve`를 연결했습니다.

`.github/workflows/ci.yml`에는 macOS·Windows·Linux × Python 3.11·3.14 검사 정의를 추가했습니다.
최초 커밋의 [원격 CI 6개 조합](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/41287990525)은 모두 통과했습니다. 실제 키체인 접근이나 네이버 메일 계정 조회도 이번
검증에서 수행하지 않았습니다. Windows·Linux 보안 저장소 구현, 새 계정 설정 CLI,
AI별 실제 연결 검증 및 릴리스 게시·산출물과 커밋의 연결 기록은 후속 티켓 범위입니다.

리뷰 수정 후 macOS Python 3.14.11에서 54개 테스트가 통과했습니다. 두 배포본 모두
대체 코드가 누락되면 메일 호출이 차단되는지, CP1252 출력에서 영어 도움말이 표시되는지 확인합니다.

빌드와 GitHub Actions 설정은 [uv 패키징 문서](https://docs.astral.sh/uv/guides/package/)와
[uv GitHub Actions 문서](https://docs.astral.sh/uv/guides/integration/github/)를 참고했습니다.
