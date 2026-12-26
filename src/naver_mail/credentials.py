"""Use the macOS backend directly. Never discover arbitrary keyring plugins."""

import json
import sys
from dataclasses import dataclass, field

from keyring.errors import KeyringLocked

from .errors import MailError
from .settings import normalize_username, read_settings

SERVICE = "local.codex.naver-mail"
ACCOUNT = "default"


def _status(exc: BaseException | None) -> int | None:
    while exc is not None:
        for arg in exc.args:
            if type(arg) is int:
                return arg
        exc = exc.__cause__
    return None


def keychain_error_detail(exc: Exception) -> str:
    status = _status(exc)
    if status == -128 or isinstance(exc, PermissionError):
        return "[store_denied] 키체인 접근 요청을 허용해 주세요."
    if status in (-25308, -25293) or isinstance(exc, KeyringLocked):
        return "[store_locked] 키체인 잠금을 풀고 macOS 터미널에서 실행해 주세요." + (
            f" (OSStatus {status})" if status in (-25308, -25293) else ""
        )
    if isinstance(exc, UnicodeError):
        return "[store_invalid] 키체인 데이터가 손상되었습니다. 다시 설정해 주세요."
    return "[store_unavailable] macOS 로그인 키체인을 사용할 수 있는지 확인해 주세요."


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str = field(repr=False)


def make_credentials(username: str, password: str) -> Credentials:
    if not password or not password.isprintable() or any(c.isspace() for c in password):
        raise MailError("공백 없이 앱 비밀번호를 입력해 주세요.")
    return Credentials(normalize_username(username), password)


def _keychain():
    if sys.platform != "darwin":
        raise MailError("[store_unavailable] 현재 macOS 키체인만 지원합니다.")
    from keyring.backends.macOS import Keyring

    return Keyring()


def read_entry(entry: str) -> Credentials:
    try:
        raw = _keychain().get_password(SERVICE, entry)
    except Exception as exc:
        raise MailError(keychain_error_detail(exc)) from None
    if raw is None:
        raise MailError("[store_missing] 연결 정보가 없습니다. naver-mail setup을 실행해 주세요.")
    try:
        data = json.loads(raw)
        if not isinstance(data["username"], str) or not isinstance(data["password"], str):
            raise ValueError
        return make_credentials(data["username"], data["password"])
    except (ValueError, TypeError, KeyError, MailError, RecursionError):
        raise MailError(
            "[store_invalid] 키체인 데이터가 손상되었습니다. 다시 설정해 주세요."
        ) from None


def load_credentials() -> Credentials:
    settings = read_settings()
    if settings is None:
        return read_entry(ACCOUNT)  # Pre-v1 installations only.
    credentials = read_entry(settings.entry)
    if credentials.username != settings.username:
        raise MailError("[store_invalid] 설정과 키체인의 메일 계정이 다릅니다.")
    return credentials


def save_credentials(credentials: Credentials, entry: str) -> None:
    try:
        _keychain().set_password(
            SERVICE,
            entry,
            json.dumps({"username": credentials.username, "password": credentials.password}),
        )
    except Exception as exc:
        raise MailError(keychain_error_detail(exc)) from None


def discard_entry(entry: str) -> None:
    if entry == ACCOUNT:
        raise ValueError
    try:
        _keychain().delete_password(SERVICE, entry)
    except Exception as exc:
        raise MailError(keychain_error_detail(exc)) from None
