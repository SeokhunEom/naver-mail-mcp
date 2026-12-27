"""Versioned, non-secret pointer to the single active credential entry."""

import hashlib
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
class Settings:
    username: str
    entry: str
    version: int = 1
    source: str = field(default_factory=store_source)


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


def _read_config(path: Path) -> dict | None:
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
        return data
    except (ValueError, RecursionError):
        raise MailError("[config_invalid] 설정 파일 형식을 확인하세요.") from None


def read_settings() -> Settings | None:
    data = _read_config(settings_path())
    if data is None:
        return None
    try:
        if type(data["version"]) is not int or data["version"] != 1:
            raise MailError("[config_version] 이 설정 버전을 지원하는 CLI를 사용해 주세요.")
        if set(data) != {"username", "entry", "version", "source"}:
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
    _write_config(settings_path(), asdict(settings))


def backup_settings() -> None:
    settings = read_settings()
    if settings is None:
        raise MailError("[config_missing] 백업할 일반 설정이 없습니다.")
    path = settings_path().with_name("config.backup.json")
    _write_config(path, asdict(settings), replace=False)


def _write_config(path: Path, data: dict, *, replace: bool = True) -> None:
    pending = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            stream.write(json.dumps(data).encode())
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            pending.replace(path)
        else:
            # Publish a complete backup only if the destination is still free.
            try:
                path.hardlink_to(pending)
            except FileExistsError:
                raise MailError(
                    "[backup_exists] 기존 config.backup.json을 다른 이름으로 보관하세요."
                ) from None
    except OSError:
        raise MailError("[config_write] 사용자 설정 폴더의 쓰기 권한을 확인해 주세요.") from None
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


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


def _account_id(username: str) -> str:
    return hashlib.sha256(username.encode()).hexdigest()


def read_exclusions(username: str) -> Exclusions | None:
    data = _read_config(settings_path().with_name("folders.json"))
    if data is None:
        return None
    try:
        if set(data) != {"version", "account", "exclusions"}:
            raise ValueError
        if type(data["version"]) is not int or data["version"] != 1:
            raise MailError("[config_version] 이 메일함 설정 버전을 지원하는 CLI를 사용하세요.")
        if not re.fullmatch(r"[a-f0-9]{64}", data["account"]):
            raise ValueError
        if data["account"] != _account_id(username):
            return None
        return Exclusions(**data["exclusions"])
    except (ValueError, TypeError):
        raise MailError("[config_invalid] folders.json의 백업을 확인하세요.") from None


def save_exclusions(username: str, value: Exclusions | None) -> None:
    path = settings_path().with_name("folders.json")
    previous = read_exclusions(username)
    if value is None:
        if previous is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                raise MailError("[config_write] 메일함 설정 삭제 권한을 확인하세요.") from None
        return
    _write_config(
        path, {"version": 1, "account": _account_id(username), "exclusions": asdict(value)}
    )


MAX_MIB = 25


def _downloads_folder() -> Path:
    home = Path.home()
    folder = home / "Downloads"
    try:
        if platform == "win32":
            import winreg

            key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as shell:
                value, _ = winreg.QueryValueEx(shell, "{374DE290-123F-4565-9164-39C4925E467B}")
                folder = Path(os.path.expandvars(value))
        elif platform == "linux":
            dirs = settings_path().parents[1] / "user-dirs.dirs"
            if dirs.exists():
                match = re.search(r'^XDG_DOWNLOAD_DIR="([^"]+)"$', dirs.read_text("utf-8"), re.M)
                if not match:
                    raise ValueError
                folder = Path(match[1].replace("$HOME/", str(home) + "/"))
        if folder.is_absolute() and folder != home and folder.is_dir():
            return folder / "Naver Mail"
    except (OSError, ValueError, TypeError):
        pass
    raise MailError("[download_config] naver-mail config downloads --folder 절대경로로 지정하세요.")


def download_settings(folder: str | None = None, max_mib: int | None = None) -> dict:
    path = settings_path().with_name("downloads.json")
    data = _read_config(path)
    if data is None:
        data = {
            "folder": folder if folder is not None else str(_downloads_folder()),
            "max_mib": MAX_MIB,
        }
    if folder is not None:
        data["folder"] = folder
    if max_mib is not None:
        data["max_mib"] = max_mib
    if (
        set(data) != {"folder", "max_mib"}
        or type(data["max_mib"]) is not int
        or not 1 <= data["max_mib"] <= MAX_MIB
        or not isinstance(data["folder"], str)
        or not Path(data["folder"]).is_absolute()
        or ".." in Path(data["folder"]).parts
        or re.search(r"[\x00-\x1f\ud800-\udfff]", data["folder"])
    ):
        raise MailError(
            f"[download_config] 다운로드 폴더 절대경로와 1~{MAX_MIB} MiB 설정을 확인하세요."
        )
    if folder is not None or max_mib is not None:
        _write_config(path, data)
    return data
