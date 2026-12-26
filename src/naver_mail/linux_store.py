"""Use only the GNOME login collection on the user's session bus."""

import os
from contextlib import closing, contextmanager
from pathlib import Path

from .errors import MailError

LOGIN = "/org/freedesktop/secrets/collection/login"
SECRETS = "org.freedesktop.secrets"
UNAVAILABLE = "[store_unavailable] GNOME Keyring 설치와 로그인 키링을 확인하세요."
SESSION = "[store_session] 데스크톱에 다시 로그인하고 같은 사용자 D-Bus 세션에서 실행하세요."
UNSAFE = "[store_unsafe] 별도 백엔드 지정을 해제하고 암호로 보호된 GNOME 로그인 키링을 사용하세요."


def error_detail(exc: Exception) -> str:
    if isinstance(exc, MailError):
        return str(exc)
    if isinstance(exc, ImportError):
        return UNAVAILABLE
    import secretstorage

    name = getattr(exc, "name", "")
    if isinstance(exc, (PermissionError, secretstorage.PromptDismissedException)) or name in (
        "org.freedesktop.DBus.Error.AccessDenied",
        "org.freedesktop.DBus.Error.AuthFailed",
    ):
        return "[store_denied] 로그인 키링 접근 권한과 승인 요청을 확인하세요."
    if (
        isinstance(exc, secretstorage.LockedException)
        or name == "org.freedesktop.Secret.Error.IsLocked"
    ):
        return "[store_locked] 암호 및 키에서 로그인 키링 잠금을 해제하세요."
    if isinstance(exc, (ConnectionError, TimeoutError, EOFError)) or name in (
        "org.freedesktop.DBus.Error.NoReply",
        "org.freedesktop.DBus.Error.Disconnected",
    ):
        return SESSION
    return UNAVAILABLE


def check_login_file() -> None:
    # GNOME Keyring can persist a passwordless collection as a text keyfile.
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    path = base / "keyrings/login.keyring"
    if not base.is_absolute() or path.is_symlink():
        raise MailError(UNSAFE)
    with path.open("rb") as stream:
        if stream.read(16) != b"GnomeKeyring\n\r\0\n":
            raise MailError(UNSAFE)


class LoginConnection:
    """Bind SecretStorage calls to the checked owner even if the bus name moves."""

    def __init__(self, connection, owner):
        self.connection = connection
        self.owner = owner

    def send_and_get_reply(self, message):
        from jeepney import HeaderFields

        message.header.fields[HeaderFields.destination] = self.owner
        return self.connection.send_and_get_reply(message, timeout=15)

    def filter(self, rule):
        return self.connection.filter(rule)

    def recv_until_filtered(self, signals, *, timeout):
        return self.connection.recv_until_filtered(signals, timeout=timeout or 60)


@contextmanager
def login_collection():
    import secretstorage
    from jeepney.bus_messages import message_bus
    from jeepney.io.blocking import Proxy

    if os.environ.get("PYTHON_KEYRING_BACKEND"):
        raise MailError(UNSAFE)
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise MailError(SESSION)
    try:
        connection = secretstorage.dbus_init()
    except PermissionError:
        raise
    except (OSError, ValueError, secretstorage.SecretServiceNotAvailableException):
        raise MailError(SESSION) from None
    with closing(connection):
        bus = Proxy(message_bus, connection, timeout=15)
        (owner,) = bus.GetNameOwner(SECRETS)
        if bus.GetNameOwner("org.gnome.keyring") != (owner,):
            raise MailError(UNSAFE)
        collection = secretstorage.Collection(LoginConnection(connection, owner), LOGIN)
        collection.ensure_not_locked()
        check_login_file()
        yield collection


class LinuxStore:
    def set_password(self, service: str, entry: str, data: str) -> None:
        with login_collection() as collection:
            collection.create_item(service, {"service": service, "entry": entry}, data.encode())

    def get_password(self, service: str, entry: str) -> str | None:
        with login_collection() as collection:
            item = next(collection.search_items({"service": service, "entry": entry}), None)
            return item.get_secret().decode() if item is not None else None

    def delete_password(self, service: str, entry: str) -> None:
        with login_collection() as collection:
            item = next(collection.search_items({"service": service, "entry": entry}), None)
            if item is not None:
                item.delete()
