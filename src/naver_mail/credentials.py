"""Use platform backends directly. Never discover arbitrary keyring plugins."""

import json
import os
from dataclasses import dataclass, field
from importlib import import_module

from keyring.errors import KeyringLocked

from . import settings as profile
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


def store_error_detail(exc: Exception) -> str:
    if isinstance(exc, UnicodeError):
        return "[store_invalid] 보안 저장소 데이터가 손상되었습니다. 다시 설정해 주세요."
    if profile.store_source() == profile.WINDOWS:
        status = getattr(exc, "winerror", None)
        if status == 5 or isinstance(exc, PermissionError):
            return "[store_denied] Windows 자격 증명 관리자 접근 권한을 확인하세요."
        if status == 1168:
            return "[store_missing] 저장 항목이 없습니다. naver-mail setup을 실행하세요."
        if status == 13:
            return "[store_invalid] 저장 항목이 손상되었습니다. 다시 설정하세요."
        return "[store_unavailable] Windows 로그인 세션과 자격 증명 관리자를 확인하세요."
    if profile.store_source() == profile.LINUX:
        from .linux_store import error_detail

        return error_detail(exc)
    status = _status(exc)
    if status == -25300:
        return "[store_missing] 키체인 항목이 없습니다."
    if status == -128 or isinstance(exc, PermissionError):
        return "[store_denied] 키체인 접근 요청을 허용해 주세요."
    if status in (-25308, -25293) or isinstance(exc, KeyringLocked):
        return "[store_locked] 키체인 잠금을 풀고 macOS 터미널에서 실행해 주세요." + (
            f" (OSStatus {status})" if status in (-25308, -25293) else ""
        )
    return "[store_unavailable] macOS 로그인 키체인을 사용할 수 있는지 확인해 주세요."


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str = field(repr=False)


def make_credentials(username: str, password: str) -> Credentials:
    if not password or not password.isprintable() or any(c.isspace() for c in password):
        raise MailError("공백 없이 앱 비밀번호를 입력해 주세요.")
    return Credentials(normalize_username(username), password)


def environment_credentials() -> Credentials:
    username = os.getenv("NAVER_MAIL_USERNAME")
    password = os.getenv("NAVER_MAIL_APP_PASSWORD")
    if not username or not password:
        raise MailError(
            "[env_missing] 실행 프로세스에 NAVER_MAIL_USERNAME과 NAVER_MAIL_APP_PASSWORD를 "
            "모두 전달하세요. GUI 앱과 터미널의 환경은 다를 수 있습니다."
        )
    try:
        if username != username.strip() or not password.isascii():
            raise MailError
        return make_credentials(username, password)
    except MailError:
        raise MailError(
            "[env_invalid] 네이버 ID 또는 @naver.com 주소와 공백 없는 ASCII 앱 비밀번호를 "
            "확인하세요."
        ) from None


class WindowsStore:
    """Use a separate generic target for each staged credential."""

    def __init__(self):
        self.api = import_module("win32cred")

    @staticmethod
    def _target(service: str, entry: str) -> str:
        return f"{service}/{entry}"

    def set_password(self, service: str, entry: str, data: str) -> None:
        self.api.CredWrite(
            {
                "Type": self.api.CRED_TYPE_GENERIC,
                "TargetName": self._target(service, entry),
                "UserName": ACCOUNT,
                "CredentialBlob": data,
                "Persist": self.api.CRED_PERSIST_LOCAL_MACHINE,
            },
            0,
        )

    def get_password(self, service: str, entry: str) -> str:
        record = self.api.CredRead(self._target(service, entry), self.api.CRED_TYPE_GENERIC, 0)
        return record["CredentialBlob"].decode("utf-16-le")

    def delete_password(self, service: str, entry: str) -> None:
        try:
            self.api.CredDelete(self._target(service, entry), self.api.CRED_TYPE_GENERIC, 0)
        except Exception as exc:
            # ERROR_NOT_FOUND already satisfies cleanup.
            if getattr(exc, "winerror", None) != 1168:
                raise


def _service() -> str:
    return SERVICE if profile.store_source() == profile.MACOS else "naver-mail-mcp"


def _credential_store():
    if profile.store_source() == profile.WINDOWS:
        return WindowsStore()
    if profile.store_source() == profile.LINUX:
        from .linux_store import LinuxStore

        return LinuxStore()
    from keyring.backends.macOS import Keyring

    return Keyring()


def read_entry(entry: str) -> Credentials:
    try:
        raw = _credential_store().get_password(_service(), entry)
    except Exception as exc:
        raise MailError(store_error_detail(exc)) from None
    if raw is None:
        raise MailError("[store_missing] 연결 정보가 없습니다. naver-mail setup을 실행해 주세요.")
    try:
        data = json.loads(raw)
        if not isinstance(data["username"], str) or not isinstance(data["password"], str):
            raise ValueError
        return make_credentials(data["username"], data["password"])
    except (ValueError, TypeError, KeyError, MailError, RecursionError):
        raise MailError(
            "[store_invalid] 보안 저장소 데이터가 손상되었습니다. 다시 설정해 주세요."
        ) from None


def load_credentials() -> Credentials:
    return credentials_for(active_settings())


def active_settings() -> profile.Settings | None:
    settings = read_settings()
    if settings is None and not profile.supports_migration():
        raise MailError("[config_missing] naver-mail setup으로 메일 계정을 설정하세요.")
    return settings


def credentials_for(settings: profile.Settings | None) -> Credentials:
    if settings is None:
        return read_entry(ACCOUNT)  # Pre-v1 installations only.
    credentials = read_entry(settings.entry)
    if credentials.username != settings.username:
        raise MailError(
            "[store_invalid] 설정과 보안 저장소의 메일 계정이 다릅니다. "
            "naver-mail setup으로 다시 설정하세요."
        )
    return credentials


def save_credentials(credentials: Credentials, entry: str) -> None:
    try:
        _credential_store().set_password(
            _service(),
            entry,
            json.dumps({"username": credentials.username, "password": credentials.password}),
        )
    except Exception as exc:
        raise MailError(store_error_detail(exc)) from None


def discard_entry(entry: str) -> None:
    if entry == ACCOUNT:
        raise ValueError
    _delete_entry(entry)


def _delete_entry(entry: str) -> None:
    try:
        _credential_store().delete_password(_service(), entry)
    except Exception as exc:
        error = MailError(store_error_detail(exc))
        if error.code != "store_missing":
            raise error from None


def clear_credentials(*, legacy: bool = False) -> str:
    if legacy and not profile.supports_migration():
        raise MailError("--legacy는 기존 macOS 연결 전용입니다.")
    settings = None if legacy else read_settings()
    if settings is None and not legacy:
        return "[config_missing] 일반 설정이 없어 삭제하지 않았습니다."
    try:
        credentials_for(settings)
    except MailError as exc:
        if exc.code == "store_missing":
            return "[store_missing] 삭제할 항목이 없습니다."
        raise
    if not legacy and read_settings() != settings:
        raise MailError("[config_changed] 설정이 변경되어 삭제를 중단했습니다.")
    entry = settings.entry if settings else ACCOUNT
    failure = None
    try:
        _delete_entry(entry)
    except (MailError, KeyboardInterrupt) as exc:
        failure = exc
    # A backend may commit the deletion before reporting an error or interruption.
    try:
        read_entry(entry)
    except MailError as exc:
        if exc.code == "store_missing":
            return "자격증명 삭제 완료. 일반 설정은 유지했습니다."
        raise MailError(f"[clear_unverified] 삭제 여부를 확인하지 못했습니다. {exc}") from None
    except KeyboardInterrupt:
        raise MailError("[clear_unverified] 삭제 확인이 중단되었습니다.") from None
    if isinstance(failure, MailError):
        raise failure
    raise MailError("[clear_failed] 보안 저장소에 항목이 남아 있습니다.")
