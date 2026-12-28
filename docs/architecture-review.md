# 전체 아키텍처 및 코드 구조 검토

로드맵 21번 · 검토 기준 `936154e`

**22번에서는 진단 테스트의 실행 순서 의존성을 먼저 없앤다.**
그다음 진단과 조회가 IMAP 클라이언트를 만들 때 쓰는 연결 옵션만 한곳에서 관리한다.
지금은 접속 시간 제한을 바꾸려면 두 경로를 함께 수정해야 한다. 한쪽만 바꾸면
진단에 성공한 환경에서도 조회가 더 일찍 끊길 수 있다. 현재 두 값은 일치한다.

ADR-0001에 따라 메일 서버는 읽기 전용이고
첨부파일 다운로드는 로컬 파일을 만든다. ADR-0002에 따라
메일 계정 하나에 대해 사용자가 선택한 출처만 쓴다. 아래 경로는 [소스](../src/naver_mail/)와
[공개 동작 테스트](../tests/)를 기준으로 추적했다. 실제 메일 계정과 AI 연결 대상의 검증은
[환경별 검증 기록](prerelease.md)에서 별도로 다룬다.

## 사용자가 연결을 준비할 때

설치된 `naver-mail`은 [cli.main](../src/naver_mail/cli.py)에서 명령을 나눈다.

| 명령 | 실행 경로와 실패 시 지켜야 할 동작 |
| --- | --- |
| `setup` | 숨김 입력으로 만든 자격증명을 [setup.configure](../src/naver_mail/setup.py)에 전달한다. `MailService.check_connection`으로 INBOX를 읽기 전용으로 선택한 뒤 새 항목을 저장하고 다시 읽는다. 기존 설정이 그대로일 때만 `settings.activate`로 교체한다. 중단 시 설정을 다시 읽어 적용 여부를 판별한다. 적용 후 이전 항목 삭제에 실패해도 새 설정은 유효하다. |
| `setup --migrate` | macOS에서 CLI가 `configure(None)`을 호출한다. 유효한 일반 설정이 이미 있어도 `configure`가 기존 키체인 항목을 직접 읽어 위의 검증과 교체 절차를 진행한다. |
| `setup --env` | [credentials.environment_credentials](../src/naver_mail/credentials.py)로 두 값을 받아 연결만 확인한다. 저장소와 일반 설정을 갱신하지 않는다. |
| `doctor` | [doctor.check](../src/naver_mail/doctor.py)가 설치 → 설정 → 자격증명 → TLS → 로그인 → 읽기 전용 선택 순으로 결과를 낸다. 기본 경로는 `active_settings`와 `credentials_for`로 설정과 저장 항목의 메일 계정을 대조한다. `--env`는 설정 단계를 건너뛴다. `--offline`은 자격증명 접근까지만 확인한다. |
| `config print --client …` | [guides.connection_guide](../src/naver_mail/guides.py)가 설치된 실행 파일의 절대 경로와 `serve` 인자를 대상별 형식으로 출력한다. 일시 실행 캐시는 거부한다. 사용자가 직접 등록하며 환경변수 방식을 선택하면 `--env`를 추가한다. 이 단계에서는 로그인하거나 AI 설정을 수정하지 않는다. |

**유지** · 기본 저장소 선택은 `credentials._credential_store`가 맡는다. macOS Keychain,
Windows 자격증명 저장소와 Linux Secret Service의 차이는 여기서 처리한다.
기본 진단과 조회에서는 일반 설정이 없는 이관 지원 환경에서만 기존 항목을 자동으로 읽는다. 손상된 설정이나 저장소 오류를
다른 출처로 재시도하면 `test_bad_settings_do_not_fall_back_or_get_overwritten`과
`test_environment_errors_never_fall_back`이 지키는 자격증명 출처 선택 규칙을 깨뜨린다.
등록 안내는 `test_registration_guide`와 `test_desktop_guide`가 설치 경로와 인자 전달을 검사한다.

## AI 연결 대상이 도구를 호출할 때

`serve` → [server.main](../src/naver_mail/server.py)에서 출처별 로더를 선택하고 stdio를 시작한다.
`list_tools`는 자격증명을 읽지 않는다. `call_tool`은 [입력 모델](../src/naver_mail/contracts.py)을
먼저 검사하고 동기 작업을 별도 스레드에서 실행한다. [MailService](../src/naver_mail/mail.py)의
`session`은 TLS 로그인 후 서버 기능을 조회하고 종료 시 LOGOUT을 보낸다.
`select`는 읽기 전용 선택에 READ-WRITE가 돌아오면 중단한다.

1. **연결과 범위** · `naver_check_connection`은 INBOX 선택까지만 확인한다.
   `naver_list_folders`는 선택 가능한 메일함과 제외 상태를 보여 준다.
   `config folders`에서 확인한 스팸·휴지통 이름은 메일 계정별로 저장한다.
2. **검색** · `naver_search_mail` → `search` → [resolve_scope](../src/naver_mail/pagination.py)에서
   기본 제외 범위 또는 명시한 메일함을 결정한다. 첫 페이지에서 `_scan`이 후보를 수집하고
   `_headers`가 해당 페이지의 헤더를 BODY.PEEK로 읽는다. 계정·조건·페이지 크기와 범위를
   대조해 다음 페이지를 연다. 일부 메일함 실패와 남은 페이지는 `scope_complete`와
   `has_more`로 구분한다. 검색 잠금은 응답 시간이 지나도 작업 스레드가 끝날 때까지 유지한다.
3. **본문** · `naver_read_mail` → `read` → `_fetch_message`는 BODY.PEEK로 원문 앞부분을
   최대 1 MiB까지 읽는다. `parse_mail`이 문자셋과 HTML을 처리한다. 원문과 본문 잘림을
   각각 보고하므로 여기서 첨부를 찾지 못해도 첨부가 없다고 단정할 수 없다.
4. **첨부 선택** · `naver_list_attachments`와 `naver_download_attachment`는 `_attachments`에서
   헤더와 BODYSTRUCTURE를 다시 읽는다. [list_parts](../src/naver_mail/attachments.py)는
   메시지 참조·MIME 부분 경로·구조 노드로 첨부 참조를 계산한다. 선택이 일치하지 않으면
   같은 이름이나 목록 순서로 대체하지 않는다. 외부 첨부 링크는 따라가지 않는다.
5. **저장** · 다운로드만 `readOnlyHint=False`다. `config downloads`로 지정한 폴더와 제한을
   [download_settings](../src/naver_mail/settings.py)에서 읽는다. [receive](../src/naver_mail/downloads.py)가
   선택한 부분을 BODY.PEEK로 나눠 받아 전송량과 디코딩 크기를 제한한다. 세션 종료 후
   `save_attachment`가 폴더와 이름을 검사하고 `_publish`가 임시 파일을 동기화한다.
   POSIX에서는 하드 링크로, Windows에서는 이름 변경으로 완료 파일을 만들며 충돌하면 번호를 붙인다.

## 함께 바꾸면 위험한 경계

| 판정 | 변경 영향과 회귀 근거 |
| --- | --- |
| 메시지 식별 유지 | `_decode_reference`가 형식을 검사하고 `_message`가 같은 자격증명으로 계정·UIDVALIDITY·UID를 확인한다. 본문과 첨부 모두 `_check_identity`로 파싱한 헤더를 대조한다. 검색 중 UIDVALIDITY가 0일 때 후보의 원시 헤더를 비교하는 `_fingerprint`는 페이지 사이의 교체를 감지한다. 두 비교를 합치면 본문과 일부 헤더의 바이트 차이까지 고려해야 한다. `test_changing_mailboxes_and_partial_pages`와 `test_reused_uid_with_zero_validity_does_not_read_wrong_message`가 각각의 경계를 검사한다. |
| MIME 처리 분리 유지 | 본문에서 얻은 첨부 요약으로 목록을 만들면 원문 상한 뒤의 파일을 놓친다. `test_attachment_selection_independent_of_body`와 `test_unknown_metadata_and_invalid_structure`가 목록 독립성과 구조 오류를 검사한다. 별도 파서 모듈로 옮기는 작업은 보류한다. 지금도 본문 표시 변경에는 부분 전송 코드를 수정할 필요가 없다. |
| 오류 변환 통합 보류 | [MailError](../src/naver_mail/errors.py)는 기존 대괄호 코드도 해석한다. CLI는 문자열을 출력하고 MCP는 `failure`로 코드와 메시지를 반환한다. 진단은 실패 단계에 따라 코드를 정한다. 읽기 전용 선택 실패도 진단은 `read_only_failed`, 연결 도구는 `readonly_failed`다. 통합하면 기존 소비자에게 보이는 값이 바뀐다. `test_doctor_rejects_read_write_response`와 `test_imap_exception_does_not_leak_credentials_or_query`를 함께 확인한다. |
| 취소와 파일 정리 책임 유지 | MCP 대기 종료는 동기 호출을 즉시 멈추지 못한다. `call_tool`의 finally에서 취소 신호를 보내고 작업자가 전송 중과 완료 파일 생성 직전에 확인한다. 마지막 확인 이후의 취소로 이미 생성한 파일을 되돌린다고 보장하지 않는다. 임시 파일의 동일성을 검사하는 작업자가 정리까지 맡아야 한다. 취소 후 정리 실패는 stderr에 임시 이름만 알린다. `test_cancel_in_progress_download`와 `test_download_reports_late_cleanup_failure`가 응답 종료 뒤의 동작까지 다룬다. |

## 22번에서 적용할 두 커밋

### 1. 진단 테스트를 단독 실행할 수 있게 한다

`uv run --locked pytest -q tests/test_doctor.py`를 새 프로세스에서 실행하면 첫 오프라인 검사가
`install_failed`로 실패한다. [진단 테스트](../tests/test_doctor.py)가 `imapclient.IMAPClient`를
함수로 교체한 뒤 처음으로 `mail`을 불러오면 `class IMAPClient(imapclient.IMAPClient)`가
함수를 상속하려다 TypeError를 낸다. [메일 테스트](../tests/test_mail.py)를 함께 수집하면
원래 클래스가 먼저 로드되어 이 문제가 가려진다. 네트워크 연결 전의 테스트 준비 문제다.

진단 테스트에서 기반 클래스 교체 전에 조회 모듈을 불러오도록 준비 순서를 고정한다.
오프라인 무접속 단언은 유지한다. 단독 실행과 메일 테스트를 포함한 실행에서 같은 결과를
얻고 설치된 CLI의 오프라인 출력도 확인한다. 문제가 생기면 이 테스트 변경만 되돌린다.

### 2. 연결 옵션을 공유한다

**개선** · [doctor.check](../src/naver_mail/doctor.py)와 [MailService.session](../src/naver_mail/mail.py)이
각각 지정하는 호스트·993 포트·TLS 기본 검증·UID 모드·연결 5초 및 읽기 10초 제한을
한 생성 함수에서 정의한다. 호출자가 클라이언트 생성자를 넘긴다. 이렇게 하면 옵션 변경 지점은
두 곳에서 한 곳으로 줄고 [FakeIMAP의 연결 검사](../tests/fakes.py)를 두 경로에 계속 쓸 수 있다.

- **남겨 둘 차이** · 진단은 기본 클라이언트로 연결 시간 초과나 연결 재설정 오류에 한 번 더 시도한다.
  조회는 한글 검색과 부분 FETCH 크기 제한이 있는 하위 클래스를 쓴다. 로그인·재시도·단계 보고와
  로그아웃은 호출자에 둔다. 생성자를 기본 인자로 고정하면 [설치 테스트](../tests/installed_sitecustomize.py)가
  교체한 생성자를 우회할 수 있다.
- **변경 전후 비교** · 각 버전에서 새 wheel과 sdist를 설치하는 `uv run --locked pytest -q tests/test_installation.py`로
  기존 설정·환경변수 선택·등록 안내·stdio 도구와 첨부 저장을 비교한다.
  `uv run --locked pytest -q tests/test_doctor.py tests/test_mail.py tests/test_mcp.py`로
  오프라인 무접속, TLS 검증과 재시도 횟수, 한글 검색, 읽음 보존, 참조 거부, 도구 스키마와
  오류·반환값, 동시 저장 충돌과 중단 후 정리를 확인한다. 마지막에 전체 테스트를 실행한다.
- **되돌리기** · 진단 단계나 도구 결과가 달라지면 해당 커밋만 `git revert`하고 같은 검사를 반복한다.
  설정 형식·저장 항목·참조 형식은 건드리지 않으므로 사용자 데이터 이관은 없다.
