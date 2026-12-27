# macOS에서 Codex CLI로 확인한 메일 조회와 첨부 저장

2026-12-28 KST · 개발자 환경에서 재현 · **16번 부분 검증**. 게시한 시험판은
첨부 저장에 실패했다. 수정한 로컬 wheel에서는 지정 폴더 저장과 미읽음 보존을 확인했다.
처음 쓰는 참여자의 README 단독 검증과 다음 게시 후보 검증이 남았다.

## 설치한 파일

두 파일 모두 `naver_mail_mcp-0.1.0rc1-py3-none-any.whl`이며 CLI 표시 버전도 같다.
서로 다른 uv 도구 경로에 설치했다. 게시 파일은 교체하지 않았다.

| 출처 | 커밋 | wheel SHA-256 |
| --- | --- | --- |
| [v0.1.0rc1](https://github.com/SeokhunEom/naver-mail-mcp/releases/tag/v0.1.0rc1) | `ef3df654e7541e956f2d2a667481ae43dd653ea6` | `102e1928434c25b33188398a13801929cfa66c7c49571979b939e2d3ce713861` |
| 로컬 수정본 | `69533d4c27ba7aa8fa1dffb02c1ab16e22237806` | `4fee5af862e9a5106a2eacdfb705b019ec6fb65f95408a74b9ec66de5cf5e266` |

- macOS 27.2.1 (26B131), arm64, 로그인 키체인, Codex CLI 0.180.0, uv 0.14.0.
  Python 3.13.18 두 설치의 의존성이 일치했다. MCP 1.26.0, IMAPClient 3.0.1,
  keyring 25.7.0, pydantic 2.12.5, pydantic-settings 2.12.0을 사용했다.
- README의 GitHub CLI 다운로드 후 태그 커밋과 릴리스 본문, SHA256SUMS, 계산한
  wheel 해시를 대조했다. [게시 후보 CI](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52123252904/attempts/3)는
  합성 검사다. 소스 배포본은 이 세션에서 설치하지 않았다.

## 실제 세션에서 관찰한 결과

1. README의 Python 3.11.18 설치와 도움말·버전 확인은 성공했다. 일반 설정 없이
   기존 키체인 항목을 조회한 오프라인 진단은 제한 환경과 권한을 허용한 재시도 모두
   `diagnosis_timeout`이었다. 비밀이 없는 임시 항목 저장·재조회·삭제는 제한 환경에서
   저장 실패 후 사용자 세션에서 통과했다. 시간 초과 원인은 확정하지 못했다.
2. 기존 설치와 같은 Python 3.13.18로 바꿨다. 두 wheel에서 기존 `default`로
   오프라인 조회, TLS, 로그인, 읽기 전용 받은메일함 선택을 확인했다. 별도 HOME으로
   실행하면 `store_missing`이 나와 실제 HOME을 유지하고 CODEX_HOME만 분리했다.
3. `config print --client codex`의 등록 명령을 직접 적용하고 `codex mcp get`으로
   실행 파일과 `serve`를 확인했다. 새 `codex app-server` 임시 스레드에서
   `mcpServerStatus/list`로 도구 6개를 발견하고 `mcpServer/tool/call`로 호출했다.
   대화형 /mcp, 자연어 요청, 앱·IDE는 확인하지 않았다.
4. Gmail에서 테스트용 일반 첨부 하나를 보냈다. 연결 확인 후 받은메일함에서 고유 제목과
   미읽음 조건으로 한 건만 검색했다. 본문 표식과 첨부 목록을 확인하고 각 단계 뒤 다시
   검색해 같은 메시지 참조와 미읽음 표시를 대조했다.
5. 게시본은 `download_incomplete`로 실패했다. 미읽음은 유지됐다. 별도 읽기 전용
   조사에서 Base64 부분의 BODYSTRUCTURE는 44바이트, BODY.PEEK 응답은 마지막
   CRLF를 포함해 46바이트였다. 수정은 Base64에서 이 두 바이트 차이만 허용한다.
6. 수정본으로 진단부터 다시 실행했다. 기본 다운로드 폴더 시도는 검증 프로세스의
   120초 제한으로 종료돼 결과 미확인이다. `config downloads --folder`로 별도
   폴더를 지정해 다시 실행하자 완료 파일 하나가 생겼다. 응답과 파일은 각각 33바이트로
   원본과 일치했다. 다운로드 뒤에도 같은 메시지가 미읽음이었다.
7. 검증용 다운로드 설정만 원복했다. 격리한 사용자 설정에서 `codex mcp remove naver-mail`
   후 새 프로세스에서 해당 서버가 사라졌다. 다른 MCP 항목과 일반 설정은 등록 전과
   TOML 값이 같았고 저장한 파일도 그대로였다. 실제 사용자 Codex 설정은 편집하지 않았다.
   README와 `credentials clear --help`에서 현재 항목과 이전 `--legacy` 대상의 구분을
   확인했다. 실제 자격증명 삭제와 프로그램 제거는 실행하지 않았다.

## 남은 검증

새 태그와 해시로 게시한 후보에서 [첫 사용 과제](first-use.md)를 반복한다.
참여자가 직접 숨김 입력으로 설정하고 저장 후 재조회, 기본 폴더 접근, 대화형 도구 호출,
본문·첨부 조회 전후의 미읽음 상태를 확인한다. 기존 키체인 재사용과 임시 항목 검사는
신규 설정 성공으로 집계하지 않는다. 주소·제목·본문·파일명·참조·개인 경로는 기록하지 않는다.
