"""Run in the user's terminal. Password input is never echoed or logged."""

import getpass
import json
import sys
import warnings
from datetime import UTC, datetime
from pathlib import Path

from .credentials import Credentials, load_credentials, normalize_username, save_credentials
from .errors import MailError


def write_status(status: str) -> None:
    """Coordination only: never record the account, password, or mail contents."""
    directory = Path(__file__).resolve().parents[2] / ".state"
    directory.mkdir(mode=0o700, exist_ok=True)
    pending = directory / "setup-result.pending"
    pending.write_text(json.dumps({"status": status, "at": datetime.now(UTC).isoformat()}))
    pending.chmod(0o600)
    pending.replace(directory / "setup-result.json")


def main() -> int:
    if not sys.stdin.isatty():
        print("직접 연 터미널에서 setup.command를 실행해 주세요.", file=sys.stderr)
        return 1
    print("네이버 메일 읽기 전용 연결 설정")
    print("네이버 앱 비밀번호를 입력합니다. 입력 중 문자가 보이지 않는 것이 정상입니다.")
    print("입력한 값은 이 맥의 키체인에 저장됩니다. 기존 연결이 있으면 교체됩니다.")
    write_status("awaiting_input")
    try:
        username = normalize_username(input("네이버 ID 또는 이메일: "))
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("네이버 애플리케이션 비밀번호: ").strip()
        if not password or any(c.isspace() for c in password):
            raise MailError("공백 없이 앱 비밀번호를 입력해 주세요.")
        credentials = Credentials(username, password)
        # Verify before replacing a working credential. Never fetch message contents here.
        from .mail import MailService

        print("네이버 연결과 읽기 전용 메일함 접근을 확인하고 있습니다…")
        MailService(credentials).check_connection()
        save_credentials(credentials)
        if load_credentials() != credentials:
            raise MailError("키체인에 저장한 연결 정보를 다시 읽지 못했습니다.")
        write_status("connected_and_saved")
        print("연결 성공. 앱 비밀번호를 macOS 키체인에 저장했습니다.")
        print("README의 Codex 등록 안내를 따라 연결한 뒤 메일 도구를 사용하세요.")
        return 0
    except MailError as exc:
        write_status("failed")
        print(str(exc), file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        write_status("cancelled")
        print("\n설정이 취소되었습니다. 저장된 연결은 변경하지 않았습니다.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
