"""Credentials stay in macOS Keychain; no secret CLI arguments or plaintext fallback."""

import json
import re
import sys
from dataclasses import dataclass, field

from .errors import MailError

SERVICE = "local.codex.naver-mail"
ACCOUNT = "default"


def keychain_error_detail(exc: Exception) -> str:
    """Expose only a numeric OSStatus, never a backend error's potentially secret text."""
    status = None
    current = exc
    while current is not None:
        codes = [arg for arg in current.args if type(arg) is int]
        if codes:
            status = codes[0]
        current = current.__cause__
    hints = {
        -25308: (
            "실행 환경에서 키체인 접근 창을 띄울 수 없습니다. macOS 터미널 앱에서 실행해 주세요."
        ),
        -25293: "키체인 인증에 실패했습니다. 로그인 키체인이 잠겨 있는지 확인해 주세요.",
        -128: "키체인 접근이 거절되었습니다. 접근 요청을 허용한 뒤 다시 실행해 주세요.",
        -67030: "Python 실행 파일의 코드 서명을 확인해야 합니다.",
    }
    detail = f" (OSStatus {status})" if status is not None else f" ({type(exc).__name__})"
    return detail + (" " + hints[status] if status in hints else "")


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str = field(repr=False)


def normalize_username(value: str) -> str:
    value = value.strip().lower()
    if "@" not in value:
        value += "@naver.com"
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,99}@naver\.com", value):
        raise MailError("네이버 ID 또는 @naver.com 이메일 주소를 입력해 주세요.")
    return value


def _keychain():
    if sys.platform != "darwin":
        raise MailError("이 연결 도구의 자격증명 저장은 macOS 키체인 전용입니다.")
    from keyring.backends.macOS import Keyring

    return Keyring()


def load_credentials() -> Credentials:
    try:
        raw = _keychain().get_password(SERVICE, ACCOUNT)
    except Exception as exc:
        raise MailError(
            "macOS 키체인에 접근할 수 없습니다. 터미널에서 setup.command를 실행하고 "
            "키체인 접근 요청을 확인해 주세요." + keychain_error_detail(exc)
        ) from None
    if raw is None:
        raise MailError("네이버 계정이 연결되지 않았습니다. setup.command를 먼저 실행해 주세요.")
    try:
        data = json.loads(raw)
        credentials = Credentials(normalize_username(data["username"]), data["password"])
        if not isinstance(credentials.password, str) or not credentials.password:
            raise ValueError
        return credentials
    except (ValueError, TypeError, KeyError, MailError):
        raise MailError(
            "저장된 계정 정보를 읽을 수 없습니다. setup.command로 다시 설정해 주세요."
        ) from None


def save_credentials(credentials: Credentials) -> None:
    try:
        _keychain().set_password(
            SERVICE,
            ACCOUNT,
            json.dumps({"username": credentials.username, "password": credentials.password}),
        )
    except Exception as exc:
        raise MailError(
            "키체인 저장에 실패했습니다. macOS 키체인 접근 요청을 확인해 주세요."
            + keychain_error_detail(exc)
        ) from None
