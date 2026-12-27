"""Versioned, non-secret pointer to the single active credential entry."""

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from sys import platform
from tempfile import NamedTemporaryFile

from .errors import MailError

MACOS = "macos-keychain"
LINUX = "linux-gnome-keyring"
WINDOWS = "windows-credential-manager"


def supports_migration() -> bool:
    return platform == "darwin"


def store_source() -> str:
    if supports_migration():
        return MACOS
    if platform == "win32":
        return WINDOWS
    if platform == "linux":
        return LINUX
    raise MailError("[store_unavailable] 현재 OS의 보안 저장소를 지원하지 않습니다.")


@dataclass(frozen=True)
class Exclusions:
    junk: str
    trash: str

    def __post_init__(self):
        for name in (self.junk, self.trash):
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"[^\x00-\x1f\x7f\ud800-\udfff]{1,500}", name)
                or name.upper() == "INBOX"
                or self.junk == self.trash
            ):
                raise ValueError


@dataclass(frozen=True)
class Settings:
    username: str
    entry: str
    version: int = 1
    source: str = field(default_factory=store_source)
    exclusions: Exclusions | None = None


USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,99}@naver\.com")


def normalize_username(value: str) -> str:
    value = value.strip().lower()
    if "@" not in value:
        value += "@naver.com"
    if not USERNAME.fullmatch(value):
        raise MailError("네이버 ID 또는 @naver.com 이메일 주소를 입력해 주세요.")
    return value


def settings_path() -> Path:
    if platform == "darwin":
        base = Path.home() / "Library/Application Support"
    elif platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if not base.is_absolute():
        raise MailError("[config_path] 사용자 설정 경로를 확인해 주세요.")
    return base / "naver-mail-mcp/config.json"


def read_settings() -> Settings | None:
    path = settings_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if not path.is_symlink():
            return None
        raise MailError("[config_read] 설정 파일 링크를 확인해 주세요.") from None
    except (OSError, UnicodeError):
        raise MailError(
            "[config_read] 설정 파일의 읽기 권한과 UTF-8 인코딩을 확인하세요."
        ) from None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
        if type(data["version"]) is not int or data["version"] not in (1, 2):
            raise MailError("[config_version] 이 설정 버전을 지원하는 CLI를 사용해 주세요.")
        required = {"username", "entry", "source", "version"}
        if data["version"] == 2:
            required.add("exclusions")
            data["exclusions"] = Exclusions(**data["exclusions"])
        if set(data) != required:
            raise ValueError
        settings = Settings(**data)
        if (
            settings.source != store_source()
            or not re.fullmatch(r"[0-9a-f]{32}", settings.entry)
            or not isinstance(settings.username, str)
            or not USERNAME.fullmatch(settings.username)
        ):
            raise ValueError
        return settings
    except (KeyError, TypeError, ValueError, RecursionError):
        raise MailError("[config_invalid] 설정이 손상되었습니다. 백업을 확인해 주세요.") from None


def activate(settings: Settings) -> None:
    path = settings_path()
    pending = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            data = asdict(settings)
            if settings.exclusions is None:
                del data["exclusions"]
            stream.write(json.dumps(data).encode())
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(path)
    except OSError:
        raise MailError("[config_write] 사용자 설정 폴더의 쓰기 권한을 확인해 주세요.") from None
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
