# v0.1.0 실제 환경 검증용 후보

26~29번은 아래 [main 실행](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/attempts/1)의
같은 후보를 사용한다. 2027-01-02 15:09:56 KST에 아래 두 파일을 재빌드 없이 [v0.1.0](https://github.com/SeokhunEom/naver-mail-mcp/releases/tag/v0.1.0)으로 게시했다.

```text
candidate-f51692bfa79d347583d99d2defe16f30a71542a4-52524566140-1
cf56fbc7e479e0d801fa1f2d10d94becaecc4151f8540387307f7981b9d9fbb4  naver_mail_mcp-0.1.0-py3-none-any.whl
ac3d78d1a2dde7bb0cde2be270f5e800cda13b28d3706c69ab75fbf3748242e5  naver_mail_mcp-0.1.0.tar.gz
```

## 파일 받기

GitHub에 로그인한 뒤 위 실행에서 이름이 정확히 일치하는 산출물을 받아 빈 폴더에 푼다.
GitHub CLI를 사용한다면 빈 폴더에서 다음 명령을 실행한다.

```sh
gh run download 52524566140 --repo SeokhunEom/naver-mail-mcp --name candidate-f51692bfa79d347583d99d2defe16f30a71542a4-52524566140-1
```

[후보 확인 절차](https://github.com/SeokhunEom/naver-mail-mcp/blob/f51692bfa79d347583d99d2defe16f30a71542a4/docs/prerelease.md#참여자)에 따라
`COMMIT`이 `f51692bfa79d347583d99d2defe16f30a71542a4`이고 `RUN`이 `52524566140-1`인지 확인한다.
두 파일에서 직접 계산한 SHA-256을 위 값과 `SHA256SUMS`에 대조한다.
일치할 때만 [해당 커밋의 README](https://github.com/SeokhunEom/naver-mail-mcp/blob/f51692bfa79d347583d99d2defe16f30a71542a4/README.md#빠른-시작)를 따른다.
만료되거나 값이 다르면 설치를 중단하고 담당자에게 알린다.

## 실제 검증 범위

**2027-01-02 KST · v0.1.0 wheel 기준.** GitHub에 정식 릴리스가 게시됐지만
[정식 승격 조건](prerelease.md#정식-승격-조건) 중 신규 키체인 설정과 Ubuntu 실제 세션 및 독립적인 첫 사용 검증이 남아 있다.

| 환경 | AI 연결 대상 | 확인한 범위 |
| --- | --- | --- |
| macOS 27.3.1 arm64 · 로그인 키체인 | Codex CLI 0.180.0 | [기존 항목으로 Python 3.13에서 조회·저장 통과](#26-macos와-codex-cli). 3.11에서 키체인 조회 시간 초과. 신규 설정 미검증 |
| Windows 11 26H2 x64 · 자격 증명 관리자 | Claude Desktop 20.12914.0.0 | [신규 설정·인증·조회·저장·등록 해제 통과](#27-windows와-claude-desktop). 선택적 자격증명 삭제 미실행 |
| Ubuntu Desktop 24.04 LTS amd64 · GNOME Keyring | Claude Code | [로그인 세션 미확보](#28-linux와-claude-code). Debian 12.13 amd64 컨테이너의 Claude Code 2.1.358 등록·해제는 실제 연결 검증에서 제외 |

다른 OS와 AI 연결 대상 조합은 이 후보에서 미검증이다. Windows 참여자는 도움을 받아 진행했으므로
[독립적인 첫 사용](first-use.md) 성공으로 집계하지 않는다.

## 공개 배포 확인

2027-01-02 KST에 로그인 없이 [공개 저장소](https://github.com/SeokhunEom/naver-mail-mcp)와
당시 main(`ca60e3a`)의 README·변경 기록·검증 문서 및 릴리스 페이지에 접근했다.
[v0.1.0-preview.1](https://github.com/SeokhunEom/naver-mail-mcp/releases/tag/v0.1.0-preview.1)과
v0.1.0 태그가 모두 위 후보 커밋을 가리켰다. 두 릴리스의 첨부 파일 세 개는 각각 SHA-256이 같았다.

- 공개 [wheel](https://github.com/SeokhunEom/naver-mail-mcp/releases/download/v0.1.0/naver_mail_mcp-0.1.0-py3-none-any.whl)과
  [소스 배포본](https://github.com/SeokhunEom/naver-mail-mcp/releases/download/v0.1.0/naver_mail_mcp-0.1.0.tar.gz)을
  [SHA256SUMS](https://github.com/SeokhunEom/naver-mail-mcp/releases/download/v0.1.0/SHA256SUMS) 및 위 해시와 대조했다.
  세 파일 모두 별도로 받은 CI 후보와 바이트 단위로 일치했다.
- macOS 27.3.1 arm64에서 uv 0.14.0과 Python 3.11.18로 두 배포본을 각각 빈 도구 환경에 설치했다.
  각각 `naver-mail 0.1.0`을 확인하고 표준 MCP 클라이언트로 `serve`에 연결해 도구 6개를 발견했다.
- wheel 환경에서 [재설치 절차](../README.md#업데이트와-이전-버전-복구)로 해시를 확인한 rc2 wheel을 설치해
  `0.1.0rc2`를 확인했다. 다시 `0.1.0`으로 복귀해 도구 6개를 확인했다. 이 검사에서는 메일 계정과 저장소를 사용하지 않았다.

게시된 파일에는 후보 커밋 당시 문서가 들어 있다. 이후 main의 문서 수정은 게시 파일에 소급되지 않는다.
파일이나 해시가 다르면 설치를 중단한다. 후보를 교체하면 새 식별자로 자동 검사와 영향받는 실제 검증을 반복한다.

## 자동 검사 결과 · 2026-12-29 KST

Python 3.11과 3.14에서 각각 Linux 218건 통과, macOS와 Windows 각 191건 통과·19건 제외였다.
Linux 전용 Secret Service 검사는 Linux에서 실행했다. 설치된 의존성 버전은 위 실행의 작업별 요약에 있다.

여섯 환경에서 동일한 wheel과 소스 배포본으로 격리 설치, CLI와 표준 MCP, 합성 설정·검색·본문 조회·첨부 저장,
문서 포함 여부를 검사했다. rc2에서 각 파일로 업데이트하고 복구한 뒤 설정과 기존 파일 보존을 확인했다.
최종 후보를 다시 내려받아 두 파일이 최초 빌드와 바이트 단위로 일치하는지 확인했다.

## 26. macOS와 Codex CLI

**2027-01-02 KST · 기존 로그인 키체인으로 검증했다.** macOS 27.3.1(26C91, arm64) 로컬 로그인 세션에서
uv 0.14.0과 Codex CLI 0.180.0의 app-server를 사용했다. [16번의 rc2 결과](macos-codex.md)는 별도 기록이다.

v0.1.0 릴리스에서 받은 두 파일의 SHA-256이 위 25번 후보와 일치했다. 후보의 `COMMIT`과 `RUN`을
확인하고 두 파일을 각각 바이트 단위로 대조했다. 같은 `naver_mail_mcp-0.1.0-py3-none-any.whl`을
두 환경에 따로 설치해 모두 `naver-mail 0.1.0` 출력을 확인했다.
두 환경의 직접 의존성은 MCP 1.30.0, IMAPClient 3.0.1, keyring 25.7.0,
pydantic 2.12.5, pydantic-settings 2.14.2로 일치했다.

- Python 3.11.18에서 오프라인 진단이 키체인 조회 단계에서 30초를 넘겨 `diagnosis_timeout`으로 끝났다.
  이 환경에서는 네이버 인증까지 진행하지 못했다.
- Python 3.13.18에서 일반 설정 파일 없이 기존 `default` 항목을 사용했다. 오프라인 자격증명 조회와
  온라인 TLS 인증서 검증, 네이버 로그인, 받은메일함 읽기 전용 선택이 모두 통과했다.

### Python 3.13.18에서 확인한 동작

1. 별도 `CODEX_HOME`에서 설치된 메일 CLI를 `codex mcp add`로 등록했다. 새 스레드에서 도구 6개를 발견하고
   Codex app-server를 통해 읽기 전용 연결을 확인했다.
2. 받은메일함에서 지정한 테스트 제목과 일치하는 미읽음 메시지 한 건을 찾았다. 첫 검색에서 확인한 메시지를
   다시 검색한 직후와 본문 조회, 첨부 목록 조회, 기본 폴더 저장, 지정 폴더 저장 직후마다
   같은 메시지 참조의 미읽음 표시를 확인했다.
3. 기본 다운로드 폴더와 한글·공백이 있는 지정 폴더에 각각 저장했다. 두 파일 모두 응답과 실측 크기가
   14바이트였고 별도로 읽기 전용 조회한 메일 내 첨부파일을 디코딩한 결과와 바이트 단위로 일치했다.
4. 임시 다운로드 설정을 원복하고 `codex mcp remove`로 등록을 해제했다. 새 스레드에서 해당 도구가
   사라졌고 다른 Codex 설정과 두 파일의 내용이 유지됐다. 자격증명 삭제 도움말을 확인하고 기존 항목은 보존했다.

앱 비밀번호 신규 숨김 입력과 키체인 저장·재조회는 보류했다. 키체인과 다운로드 폴더의 최초 접근 승인 과정,
Codex 앱·IDE 및 첫 사용자 검증은 이 결과에 포함하지 않는다.

## 27. Windows와 Claude Desktop

**2027-01-02 KST · 필수 검증 통과.** 참여자가 Windows 11 26H2(빌드 26300.10253, x64)에
직접 로그인해 관리자 권한 없이 PowerShell과 Claude Desktop(Windows 패키지 20.12914.0.0)을 실행했다.
[17번의 rc2 기록](windows-claude-desktop.md)은 이전 후보에만 해당한다.

### 후보 자동 검사와 합성 검사 · 2026-12-29 KST

위 25번 후보를 다시 받아 `COMMIT`과 `RUN`을 대조했다. wheel과 소스 배포본의 SHA-256은
각각 위 표기와 `SHA256SUMS`에 일치했다. [Windows 3.11 작업](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/job/162502388503)과
[3.14 작업](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/job/162502388432)은 모두 통과했다.

macOS 27.2.1 arm64에서 uv 0.14.0과 Python 3.13.18로 두 파일을 각각 격리 설치했다.
각 배포본에서 대체 WinCred와 합성 IMAP을 이용한 설정·진단과 메일 조회, Claude Desktop 설정 출력,
첨부 저장 두 경우(새 파일·동명 파일), 자격증명 삭제까지 5건씩 통과했다.
첨부 저장은 출력된 JSON으로 표준 MCP 클라이언트를 실행해 한글과 공백이 있는 폴더에서 확인했다.

### Windows 참여자 검증 결과 · 2027-01-02 KST

참여자는 25번 후보의 `COMMIT`과 `RUN`을 확인하고 두 파일의 SHA-256을 위 값과
`SHA256SUMS`에 대조했다. 설치한 파일은 `naver_mail_mcp-0.1.0-py3-none-any.whl`이다.
초기 설치에서 OS 오류 5와 11001이 발생했다. 참여자의 PowerShell에서 uv 0.11.31로
설치한 뒤 도구 환경의 Python 3.11.15와 naver-mail 0.1.0을 확인했다.

| 단계 | 참여자가 확인한 결과 |
| --- | --- |
| 메일 계정 설정 | 참여자가 앱 비밀번호를 직접 숨김 입력했다. Windows 자격 증명 관리자에 저장한 뒤 재조회에 성공했다. |
| 진단 | 오프라인 설정·자격증명 검사와 온라인 TLS 인증서 검증, 네이버 로그인, 받은메일함 읽기 전용 선택이 통과했다. |
| Claude Desktop 등록 | 설정 출력 전후 파일 해시가 같았다. 참여자가 로컬 스크립트로 서버를 추가하고 기존 설정 보존을 확인했다. 앱을 완전히 재시작한 뒤 도구 6개를 발견하고 연결에 성공했다. |
| 검색과 조회 | 검색 결과는 부분 실패 없이 한 건이었다. 본문 첫 줄과 첨부 한 개를 확인했다. 목록에서는 크기가 제공되지 않았다. |
| 미읽음 유지 | 검색 전과 검색·본문 조회·첨부 목록 조회·다운로드 직후까지 총 5회 같은 메시지가 미읽음이었다. |
| 첨부파일 다운로드 | 한글과 공백이 있는 폴더에서 기존 동명 파일의 SHA-256이 유지됐다. 새 파일의 보고 크기와 실측값은 원본과 같은 14바이트였고 SHA-256도 원본과 일치했다. |
| 등록 해제 | 도구 6개가 사라졌다. 대상 서버만 제외한 설정이 일치했고 기존 파일과 새 파일도 그대로였다. |
| 자격증명 삭제 안내 | 도움말에서 현재 설정에 연결된 항목만 삭제하는 것을 확인했다. 선택 사항인 삭제는 실행하지 않아 삭제 후 `store_missing` 동작은 미검증이다. |

이 결과는 해당 Windows 환경과 후보에 한정한다. AI의 도움을 받아 진행했으므로 29번의 독립적인 첫 사용 검증에는 포함하지 않는다.

## 28. Linux와 Claude Code

**2027-01-02 KST · 실제 세션 미검증.** Ubuntu Desktop 24.04 LTS amd64의 GNOME 암호 로그인
세션을 사용할 수 없었다. [18번의 rc2 기록](linux-claude-code.md)과 아래 컨테이너 검사는
이번 후보의 실제 환경 통과 근거에서 제외한다.

### 후보 확인과 격리 검사

25번 산출물을 다시 받아 `COMMIT`과 `RUN`을 확인했다. 위 wheel과 소스 배포본의 SHA-256은
각각 [후보 식별 정보](#v010-실제-환경-검증용-후보)와 `SHA256SUMS`에 일치했다.
후보 CI의 [Ubuntu 3.11](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/job/162502388403)과
[3.14](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/job/162502388442) 작업도 통과했다.

Debian 12.13 amd64 컨테이너에서 uv 0.9.30과 Python 3.11.14를 사용했다.

- 두 파일을 각각 격리 설치하고 후보 커밋의 설치 검사 중 Linux와 Claude Code 관련 6건씩 총 12건을 통과했다.
  합성 D-Bus와 IMAP으로 설정·진단·자격증명 삭제를 확인했다. 세션 누락(`store_session`)과
  키링 잠김(`store_locked`)을 각각 해소한 뒤 설정 변경 없이 오프라인 진단이 통과했다.
- 등록 안내에서 추출한 명령으로 표준 MCP 클라이언트가 서버를 실행했다. 검색과 본문·첨부 목록 조회 후
  한글과 공백이 있는 폴더에 저장했다. 새 파일은 원본과 일치했고 기존 동명 파일과 일반 설정이 유지됐다.
- 별도로 wheel을 uv tool로 설치했다. 네트워크를 끈 컨테이너에서 일반 사용자로 Claude Code 2.1.358에
  안내된 명령을 적용했다. `mcp get`에서 개인 범위와 실행 경로 및 `serve`를 확인했다.
  프로젝트에 `.mcp.json`은 생기지 않았다. 해제 후 목록에 미리 등록한 다른 서버만 남았다.
  신뢰하지 않은 폴더에서 상태는 `Not checked`였다. Claude Code 대화에서 도구를 호출하지 않았다.

### Ubuntu 참여자 검증 기록표

모든 단계가 미실행이다. [파일 받기](#파일-받기)부터 다시 확인하고 후보 커밋의 한국어 README를 따른다.
참여자와 조회 결과가 AI 서비스에 전달될 수 있음을 확인하고 전용 테스트 사용자와 비민감 메시지를 사용한다.

| 단계 | 기록할 결과 |
| --- | --- |
| 설치 | 날짜·OS 버전·CPU·GNOME 세션·Claude Code·uv·도구 환경 Python 버전과 후보 식별자·설치 파일명·SHA-256 |
| 설정과 진단 | 사용자 D-Bus 확인, 참여자 직접 숨김 입력, GNOME 로그인 키링 저장·재조회, 오프라인 진단과 네이버 인증 결과 |
| 복구 | 전용 세션에서만 로그인 키링을 잠가 오프라인 진단 후 즉시 잠금 해제. 별도로 `env -u DBUS_SESSION_BUS_ADDRESS naver-mail doctor --offline` 실행. 각 오류 코드와 정상 환경에서 재진단 결과 |
| 개인 등록 | 같은 터미널에서 직접 등록하고 새 Claude Code 세션에서 사용자·D-Bus·설정 및 데이터 경로 일치 여부와 `/mcp` 연결·도구 발견 결과 확인 |
| 미읽음 유지 | 네이버 목록에서 본문을 열지 않고 같은 메시지를 총 5회 확인. 시작 전과 Claude Code의 검색·본문 조회·첨부 목록 조회·다운로드 직후 각각 기록 |
| 파일 확인 | 지정 폴더의 새 파일 크기와 SHA-256을 원본과 로컬에서 비교한 결과 및 기존 동명 파일 보존 여부 |
| 등록 해제 | 개인 범위에서 해당 서버만 제거한 뒤 새 세션에서 도구 소멸과 다른 설정·다운로드 파일 보존 확인 |
| 자격증명 | `naver-mail credentials clear --help`로 삭제 범위 확인. 동의한 테스트 항목만 선택적으로 삭제하고 실행한 경우 오프라인 진단의 `store_missing` 확인 |

실패·건너뜀은 미완료로 남긴다. 개인 주소·비밀번호·메일·경로·원본 로그는 기록하지 않는다.
후보가 바뀌면 새 식별자로 다시 검증한다.
