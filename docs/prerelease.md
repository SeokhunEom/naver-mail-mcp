# v0.1.0rc2 시험판 검증

**2026-12-28 KST · 정식 릴리스 보류.** 비공개 저장소의
[게시된 시험판](https://github.com/SeokhunEom/naver-mail-mcp/releases/tag/v0.1.0rc2)은
커밋 `0aa6ad7141383ae684823ff6db0364e25429d52f`에서 빌드했다.
[변경 기록](../CHANGELOG.md) · [고정 설치](../README.md#산출물-설치) · [이전 버전 복구](../README.md#업데이트와-이전-버전-복구)

## rc2 실제 환경 대조

| 환경 | 기본 보안 저장소 | AI 연결 대상 | 2026-12-28 KST 확인 결과 |
| --- | --- | --- | --- |
| macOS 27.2.1 arm64 | 기존 Keychain | Codex CLI 0.180.0 app-server | [Python 3.13.18로 네이버 인증·검색·본문·첨부 저장·미읽음 유지·등록 해제 확인](macos-codex.md). 신규 숨김 입력·저장·재조회 보류 |
| Windows 버전·CPU 미확인 | Credential Manager | Claude Desktop 버전 미확인 | [실제 로그인 세션 미실행](windows-claude-desktop.md). 대체 저장소로만 검사 |
| Ubuntu Desktop 24.04 LTS amd64 GNOME 목표 | GNOME Keyring | Claude Code 실제 세션 버전 미확인 | [데스크톱 미실행](linux-claude-code.md). Debian 컨테이너의 등록 검사만으로 판정하지 않음 |

다른 OS·AI 조합도 미검증이다. macOS Python 3.11의 키체인 승인 후 로그인은 미확인이다.
[처음 사용하는 참여자](first-use.md)가 README만으로 검색과 다운로드를 마치고
연결 해제와 자격증명 삭제 방법을 찾았다는 기록도 없다.

## 게시 파일 대조

[CI 실행 52131690308](https://github.com/SeokhunEom/naver-mail-mcp/actions/runs/52131690308/attempts/3)에서
세 OS × Python 3.11·3.14의 격리 설치와 합성 검사가 통과했다.
macOS·Windows에서 제외된 Linux Secret Service 검사는 해당 OS의 통과 범위에서 뺀다.
태그 커밋을 확인하고 다시 받은 두 파일의 SHA-256을 릴리스 본문과 `SHA256SUMS`에 대조했다.

```text
aa4065c07d264eb4ef4129e227d2dee3d3cdc8dec38578742c771d9e4b8e11ea  naver_mail_mcp-0.1.0rc2-py3-none-any.whl
e1df10a748054e8c4ee31619a2f6b5749ac1f0f4f8273dcbdb4dfec19c82233d  naver_mail_mcp-0.1.0rc2.tar.gz
```

2026-12-28 macOS 27.2.1 arm64에서 다음을 확인했다.

- uv 0.14.0과 Python 3.11.18로 두 파일을 각각 격리 설치해 도움말과 버전 출력을 확인했다.
  별도 wheel 설치 환경에서 rc2 → rc1 → rc2 재설치 후 각 버전을 확인했다. 실제 계정 설정은 변경하지 않았다.
- Python 3.13.18로 두 파일의 MCP 도구 발견·합성 메일 조회·첨부 저장 검사 18건이 통과했다.
- 두 파일의 MIT 라이선스·제3자 고지와 README, 소스 배포본의 변경 기록·시험판 안내는 태그와 일치했다.
  다만 게시된 소스 배포본에는 README에서 연결한 macOS 검증 문서가 빠졌다.
  이 저장소에서 문서와 패키지 구성을 보완했다. 같은 버전으로 다시 빌드해도 위 게시 파일과 구분한다.

## 정식 승격 조건

1. 게시 대상과 정식 버전을 확정하고 README의 태그·파일명·버전 출력, 변경 기록과 복구 안내를 맞춘다.
   rc2 태그나 파일을 덮어쓰지 않는다. 정식 버전으로 바뀐 산출물에는 새 커밋과 해시를 기록한다.
2. 그 후보로 세 OS CI와 설치 검사를 다시 통과하고 위 세 실제 환경과 첫 사용 검증을 완료한다.
   검색·본문·첨부 조회 전후의 미읽음 유지와 저장된 파일을 확인한다.
   필수 검증이 하나라도 빠지거나 실패한 경우와 검증한 후보가 다른 경우에는 시험판을 유지한다.
3. 게시 승인 후 검증한 파일 그대로 배포한다. 빈 폴더에서 README의 고정 명령으로 다시 받아
   태그·해시·설치·CLI 버전을 확인한 뒤에만 정식 게시 완료로 기록한다.

실제 검증은 개인 환경에서 한다. 비밀번호, 주소, 메일, 원본 로그, 개인 경로는
CI 입력·로그·산출물·이슈에 남기지 않는다.

## 시험판 후보 선택과 게시 절차

아래 rc2 명령은 기존 게시 당시의 예시다. 새 시험판에는 새 버전과 파일명을 사용한다.

1. [Package and test](https://github.com/SeokhunEom/naver-mail-mcp/actions/workflows/ci.yml)에서
   해당 커밋의 성공한 실행을 선택한다. Linux·macOS·Windows × Python 3.11·3.14가
   같은 wheel·소스 배포본의 SHA-256을 대조하고 각각 격리 설치한다.
   설정 → MCP 검색 → 읽기 → 첨부 저장과 파일 바이트, 공개 계약·읽기 전용·비밀 노출·설정 및 기존 파일 보존 회귀를 검사한다.
   플랫폼별 제외·skip은 성공 범위에서 뺀다. 필수 검사가 빠지면 게시하지 않는다.
2. 전체 실행이 성공한 경우에만 아래처럼 새 폴더에 후보를 받는다. `RUN_ID`와 `SHA`를
   실제 실행 번호와 전체 소스 커밋으로 바꾼다. `unverified`는 중간 파일이다.

   ```sh
   gh run download RUN_ID --repo SeokhunEom/naver-mail-mcp --name candidate-SHA --dir candidate
   cd candidate
   cat COMMIT RELEASE.md
   shasum -a 256 -c SHA256SUMS
   ```

3. 커밋, 파일명, 해시, 실행 요약을 대조한다. 승인 후 해당 커밋으로 시험판을 만든다.
   다시 빌드하거나 기존 태그의 파일을 바꾸지 않는다.

   ```sh
   gh release create v0.1.0rc2 --repo SeokhunEom/naver-mail-mcp --target SHA --prerelease --title "naver-mail-mcp 0.1.0rc2" --notes-file RELEASE.md naver_mail_mcp-0.1.0rc2-py3-none-any.whl naver_mail_mcp-0.1.0rc2.tar.gz SHA256SUMS
   ```

4. 빈 폴더와 새 uv 도구 환경에서 README의 고정 다운로드·설치를 반복한다.
   게시 파일 해시와 태그 커밋, `naver-mail --version`의 `0.1.0rc2`을 대조하고 결과를 남긴다.
   코드·커밋·배포 파일이 달라지면 새 후보로 다시 검증한다.

## 의존성과 후속 기록

개발과 테스트 실행기는 `uv sync --locked`를 사용한다. 사용자 설치와 CI 격리 설치는
패키지 메타데이터로 새로 해결한다. MCP·IMAPClient·keyring과 OS별 직접 의존성은
버전을 고정하고 Pydantic 계열은 호환 범위로 제한한다. 전이 의존성과 소스 빌드 도구는
설치 시점에 달라질 수 있다. 파일 해시만으로 전체 환경이 같다고 판단하지 않는다.
의존성이 달라지면 해당 환경 검사를 다시 하고 차이를 기록한다.

```text
날짜 / 검증자 / 태그 / 커밋 / CI 실행 URL과 결과·제외 =
wheel 파일명·SHA-256 / 소스 배포본 파일명·SHA-256 / 설치한 파일 =
OS 버전·CPU / 데스크톱·세션 / 보안 저장소 / AI 앱·버전 =
uv·Python·설치 의존성 버전 / CLI 버전 / 게시본 재설치 =
설정·저장·재조회 / 네이버 로그인 / AI 등록·호출 / 검색·읽음 유지 / 다운로드 =
단계별 통과·실패·건너뜀·미확인 / 가린 오류 코드 / 지원 한계 =
```
