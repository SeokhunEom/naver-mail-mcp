# v0.1.0rc2 시험판 검증

대상은 [SeokhunEom/naver-mail-mcp](https://github.com/SeokhunEom/naver-mail-mcp/releases)의
`naver-mail-mcp` 0.1.0rc2이다. 이 문서는 후보 준비 절차다. 게시 여부는 Releases에서 확인한다.
[변경 기록](../CHANGELOG.md) · [설치와 복구](../README.md#산출물-설치)

## 지원 목표와 실제 결과

| OS | 보안 저장소 | AI 연결 대상 | 실제 설치·인증·호출 |
| --- | --- | --- | --- |
| macOS 27.2.1 arm64 | 기존 Keychain | Codex CLI 0.180.0 | [rc2 게시본 인증·조회·기본 및 지정 폴더 저장 통과](macos-codex.md) · Python 3.13.18, 신규 설정 보류 |
| Windows | Credential Manager | Claude Desktop | [실제 세션 미검증 · rc2 확인 절차](windows-claude-desktop.md) |
| Ubuntu GNOME | GNOME Keyring | Claude Code | [실제 세션 미검증 · rc2 등록 검사](linux-claude-code.md) |

다른 조합도 미검증이다. 자동 검사에는 합성 메시지와 대체 저장소만 사용한다.
실제 검증은 개인 환경에서 한다. 비밀번호, 주소, 메일, 원본 로그, 개인 경로는
CI 입력·로그·산출물·이슈에 남기지 않는다.

## 후보 선택과 게시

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
