# v0.1.0 실제 환경 검증용 후보

26~29번은 아래 [main 실행](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/attempts/1)의
같은 후보를 사용한다. 정식 릴리스는 미게시 상태다.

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

| 티켓 | 확인할 환경 | 상태 |
| --- | --- | --- |
| 26 | macOS 로그인 키체인 · Codex | 미검증 |
| 27 | Windows Credential Manager · Claude Desktop | [미검증](#27-windows와-claude-desktop) |
| 28 | Ubuntu GNOME Keyring · Claude Code | 미검증 |
| 29 | [첫 사용자](first-use.md)가 README만 보고 설치부터 연결 해제까지 수행 | 미검증 |

각 결과에는 후보 식별자와 설치한 파일명·해시를 남긴다. 개인 주소와 비밀번호, 메일 내용, 개인 경로, 원본 로그는 남기지 않는다.
게시 전까지 검증한 두 파일을 그대로 보관한다. 후보를 교체하면 새 식별자로 자동 검사와 영향받는 실제 검증을 반복한다.

## 자동 검사 결과 · 2026-12-29 KST

Python 3.11과 3.14에서 각각 Linux 218건 통과, macOS와 Windows 각 191건 통과·19건 제외였다.
Linux 전용 Secret Service 검사는 Linux에서 실행했다. 설치된 의존성 버전은 위 실행의 작업별 요약에 있다.

여섯 환경에서 동일한 wheel과 소스 배포본으로 격리 설치, CLI와 표준 MCP, 합성 설정·검색·본문 조회·첨부 저장,
문서 포함 여부를 검사했다. rc2에서 각 파일로 업데이트하고 복구한 뒤 설정과 기존 파일 보존을 확인했다.
최종 후보를 다시 내려받아 두 파일이 최초 빌드와 바이트 단위로 일치하는지 확인했다.

## 27. Windows와 Claude Desktop

**2026-12-29 KST · 실제 세션 미실행.** 사용할 수 있는 Windows 로그인 세션이 없어
설치 전에 멈췄다. Windows 버전·CPU·세션과 Claude Desktop·uv·Python 버전은 미확인이다.
[17번의 rc2 기록](windows-claude-desktop.md)은 이전 후보에만 해당한다.

위 25번 후보를 다시 받아 `COMMIT`과 `RUN`을 대조했다. wheel과 소스 배포본의 SHA-256은
각각 위 표기와 `SHA256SUMS`에 일치했다. [Windows 3.11 작업](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/job/162502388503)과
[3.14 작업](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52524566140/job/162502388432)은 모두 통과했다.

macOS 27.2.1 arm64에서 uv 0.14.0과 Python 3.13.18로 두 파일을 각각 격리 설치했다.
각 배포본에서 대체 WinCred와 합성 IMAP을 이용한 설정·진단과 메일 조회, Claude Desktop 설정 출력,
첨부 저장 두 경우(새 파일·동명 파일), 자격증명 삭제까지 5건씩 통과했다.
첨부 저장은 출력된 JSON으로 표준 MCP 클라이언트를 실행해 한글과 공백이 있는 폴더에서 확인했다.

### 실제 세션 재개 절차

Windows 참여자는 [파일 받기](#파일-받기)부터 다시 확인하고 해당 커밋의 한국어 README를 따른다.
관찰자는 [실제 세션 절차](windows-claude-desktop.md#실제-세션에서-확인할-항목)와
[가린 결과 양식](first-use.md#가린-결과-양식)을 사용한다. WSL과 대체 저장소는 제외한다.

| 확인할 항목 | 실제 결과 |
| --- | --- |
| PowerShell 설치와 버전 확인, 참여자 숨김 입력, 자격 증명 관리자 저장·재조회 | 미실행 |
| 오프라인 진단과 네이버 인증 | 미실행 |
| 직접 등록과 기존 설정 보존, 완전 재시작 후 도구 발견과 연결 확인 | 미실행 |
| 비민감 메시지 한 건의 미읽음 상태(검색 전 → 검색 후 → 본문 조회 후 → 첨부 목록 조회 후 → 다운로드 후) | 5회 모두 미확인 |
| 한글·공백 경로의 동명 파일 보존과 새 파일 크기·내용의 로컬 대조 | 미실행 |
| 등록 해제와 재시작 후 도구 제거, 다른 설정과 다운로드 파일 보존 | 미실행 |
| 자격증명 삭제 안내 확인과 참여자가 동의한 테스트 항목만 삭제 | 미실행 |
