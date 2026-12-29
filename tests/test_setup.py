"""Public CLI behavior with isolated user settings, IMAP and Keychain."""

import getpass
import json
import ssl
import sys
import warnings
from pathlib import Path

import pytest
from imapclient.exceptions import LoginError

from naver_mail import cli, credentials, mail, settings
from naver_mail.errors import MailError
from tests.fakes import FakeIMAP

SECRET = "synthetic-private-value"


class Keychain:
    def __init__(self):
        self.entries = {"default": json.dumps({"username": "legacy", "password": "legacy-secret"})}
        self.failure = ""

    def get_password(self, service, account):
        assert service == credentials.SERVICE
        if self.failure == "mismatch":
            return self.entries["default"]
        if self.failure == "locked":
            raise RuntimeError(-25308, SECRET)
        if self.failure == "missing":
            return None
        if self.failure == "invalid":
            return SECRET
        return self.entries.get(account)

    def set_password(self, service, account, data):
        assert service == credentials.SERVICE and account not in self.entries
        if self.failure == "unavailable":
            raise RuntimeError(SECRET)
        if self.failure == "denied":
            raise RuntimeError(-128, SECRET)
        self.entries[account] = data
        if self.failure == "interrupt":
            raise KeyboardInterrupt

    def delete_password(self, service, account):
        if self.failure == "cleanup":
            raise PermissionError(SECRET)
        if account not in self.entries:
            raise RuntimeError(-25300)
        del self.entries[account]


@pytest.fixture
def terminal(tmp_path, monkeypatch, capsys):
    keychain = Keychain()
    client = FakeIMAP()
    monkeypatch.setattr(settings, "platform", "darwin")
    monkeypatch.setattr(settings, "settings_path", lambda: tmp_path / "user/config.json")
    monkeypatch.setattr(credentials, "_credential_store", lambda: keychain)
    monkeypatch.setattr(mail, "IMAPClient", client.factory)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: SECRET)

    def invoke(*args, user="reader", status=0):
        monkeypatch.setattr(sys, "argv", ["naver-mail", *args])
        monkeypatch.setattr("builtins.input", lambda prompt: user)
        if status:
            with pytest.raises(SystemExit) as error:
                cli.main()
            assert error.value.code == status if isinstance(error.value.code, int) else status == 1
            message = str(error.value.code)
        else:
            cli.main()
            message = ""
        out, err = capsys.readouterr()
        output = out + err + message
        assert SECRET not in output and "legacy-secret" not in output
        return output

    return invoke, client, keychain


def test_migration_and_replacement(terminal):
    invoke, client, store = terminal
    legacy = store.entries.copy()
    migrated = invoke("setup", "--migrate")
    assert "설정 완료" in migrated and "legacy@naver.com" not in migrated
    assert client.calls == [("login", "legacy@naver.com"), ("select", "INBOX", True)]
    assert credentials.load_credentials().password == "legacy-secret"
    assert "설정 완료" in invoke("setup", user="Reader")
    assert "reader@naver.com" in invoke("config")
    assert credentials.load_credentials() == credentials.Credentials("reader@naver.com", SECRET)
    assert store.entries["default"] == legacy["default"] and len(store.entries) == 2
    path = settings.settings_path()
    assert list(path.parent.iterdir()) == [path]
    assert set(json.loads(path.read_text())) == {"username", "version", "entry", "source"}
    assert SECRET not in path.read_text()


@pytest.mark.parametrize(
    "failure,code",
    [
        ("unavailable", "store_unavailable"),
        ("denied", "store_denied"),
        ("locked", "store_locked"),
        ("invalid", "store_invalid"),
        ("missing", "store_missing"),
        ("mismatch", "store_mismatch"),
        ("interrupt", "중단"),
        ("tls", "tls_failed"),
        ("login", "auth_failed"),
        ("readonly", "readonly_failed"),
        ("write", "config_write"),
        ("eof", "중단"),
        ("cancel", "중단"),
        ("echo", "중단"),
        ("pipe", "로컬 터미널"),
    ],
)
def test_failed_replacement_preserves_connection(terminal, failure, code, monkeypatch):
    invoke, client, store = terminal
    invoke("setup", "--migrate")
    previous = settings.settings_path().read_bytes()
    entries = store.entries.copy()
    store.failure = failure

    def reject(*args, **kwargs):
        if failure == "echo":
            warnings.warn(SECRET, getpass.GetPassWarning, stacklevel=2)
            pytest.fail("getpass must not fall back to visible input")
        raise {
            "login": LoginError,
            "tls": ssl.SSLError,
            "write": PermissionError,
            "eof": EOFError,
            "cancel": KeyboardInterrupt,
        }[failure](SECRET)

    if failure in ("login", "tls"):
        monkeypatch.setattr(client, "login", reject)
    if failure == "readonly":
        monkeypatch.setattr(client, "select_folder", lambda *a, **kw: {b"READ-WRITE": True})
    if failure == "write":
        monkeypatch.setattr(Path, "replace", reject)
    if failure in ("eof", "cancel", "echo"):
        monkeypatch.setattr(getpass, "getpass", reject)
    if failure == "pipe":
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    output = invoke("setup", status=1)
    assert code in output and "설정 완료" not in output
    assert settings.settings_path().read_bytes() == previous
    assert store.entries == entries
    store.failure = ""
    assert credentials.load_credentials().username == "legacy@naver.com"


@pytest.mark.parametrize("failure", ["interrupt_after", "cleanup"])
def test_after_commit_reports_new_account(terminal, monkeypatch, failure):
    invoke, _, store = terminal
    invoke("setup", "--migrate")
    original = Path.replace

    def interrupt(*args):
        original(*args)
        raise KeyboardInterrupt

    if failure == "interrupt_after":
        monkeypatch.setattr(Path, "replace", interrupt)
        assert "설정 완료" in invoke("setup")
        assert len(store.entries) == 2 and "default" in store.entries
    else:
        store.failure = failure
        assert "새 설정이 적용" in invoke("setup", status=1)
    assert credentials.load_credentials().username == "reader@naver.com"


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", True),
        ("version", 2),
        ("entry", "default"),
        ("source", "plaintext"),
        ("password", SECRET),
        ("username", "invalid@example.org"),
    ],
)
def test_bad_settings_do_not_fall_back_or_get_overwritten(terminal, field, value):
    invoke, _, store = terminal
    invoke("setup")
    path = settings.settings_path()
    data = json.loads(path.read_text())
    data[field] = value
    path.write_text(json.dumps(data))
    before = store.entries.copy()
    invoke("config", status=1)
    invoke("config", "backup", status=1)
    assert not path.with_name("config.backup.json").exists()
    invoke("credentials", "clear", status=1)
    invoke("setup", status=1)
    with pytest.raises(MailError):
        credentials.load_credentials()
    assert store.entries == before and json.loads(path.read_text()) == data


def test_no_implicit_legacy_retry_or_password_arguments(terminal):
    invoke, _, store = terminal
    invoke("setup", "--password", SECRET, status=2)
    invoke("setup")
    store.entries = {"default": store.entries["default"]}
    with pytest.raises(MailError, match="store_missing"):
        credentials.load_credentials()
    assert "reader@naver.com" in invoke("config")


def test_environment_validation_leaves_keychain_and_settings_untouched(terminal, monkeypatch):
    invoke, client, store = terminal
    monkeypatch.setenv("NAVER_MAIL_USERNAME", "Temporary")
    monkeypatch.setenv("NAVER_MAIL_APP_PASSWORD", SECRET)
    invoke("setup")
    previous = store.entries.copy()
    client.calls.clear()
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    output = invoke("setup", "--env")
    assert "읽기 전용" in output and "GUI" in output and "temporary" not in output.lower()
    assert client.calls == [("login", "temporary@naver.com"), ("select", "INBOX", True)]
    assert store.entries == previous
    assert "reader@naver.com" in invoke("config")
    assert "Invalid arguments" in invoke("setup", "--env", "--migrate", status=2)


@pytest.mark.parametrize(
    ("username", "password", "code"),
    [
        (None, SECRET, "env_missing"),
        ("reader", "", "env_missing"),
        ("another@example.com", SECRET, "env_invalid"),
        ("reader\n", SECRET, "env_invalid"),
        ("reader", SECRET + " ", "env_invalid"),
        ("reader", SECRET, "auth_failed"),
    ],
)
def test_environment_errors_never_fall_back(terminal, monkeypatch, username, password, code):
    invoke, client, store = terminal

    def reject(user, value):
        raise LoginError(value)

    monkeypatch.setattr(client, "login", reject)
    monkeypatch.delenv("NAVER_MAIL_USERNAME", raising=False)
    if username is not None:
        monkeypatch.setenv("NAVER_MAIL_USERNAME", username)
    monkeypatch.setenv("NAVER_MAIL_APP_PASSWORD", password)
    output = invoke("setup", "--env", status=1)
    assert f"[{code}]" in output
    assert "설정 없음" in invoke("config")


def test_exclusions_do_not_follow_account_replacement(terminal):
    invoke, _, _ = terminal
    invoke("setup")
    args = ("config", "folders")
    selected = invoke(*args, "--junk", "Spam", "--trash", "삭제 & 보관 ")
    assert json.loads(selected)["scope_status"] == "user"
    assert json.loads(invoke(*args, "--reset"))["scope_status"] == "server"
    invoke(*args, "--junk", "Spam", "--trash", "삭제 & 보관 ")
    invoke("setup", user="another")
    assert json.loads(invoke(*args))["scope_status"] == "server"
    assert "exclusions" not in json.loads(settings.settings_path().read_text())


def test_clear_keeps_pointer_to_prevent_legacy_fallback(terminal):
    invoke, _, store = terminal
    invoke("setup")
    path = settings.settings_path()
    previous = path.read_bytes()
    assert "삭제 완료" in invoke("credentials", "clear")
    assert set(store.entries) == {"default"}
    assert path.read_bytes() == previous
    with pytest.raises(MailError, match="store_missing"):
        credentials.load_credentials()
    assert "store_missing" in invoke("credentials", "clear")
    assert "설정 완료" in invoke("setup")


@pytest.mark.parametrize("fault", ["cleanup", "ignored", "interrupt", "unverified"])
def test_clear_reports_observed_result(terminal, fault, monkeypatch):
    invoke, _, store = terminal
    invoke("setup")
    store.failure = fault
    original = store.delete_password

    def delete(service, account):
        if fault == "ignored":
            return
        original(service, account)
        if fault == "interrupt":
            raise KeyboardInterrupt
        store.failure = "locked"

    monkeypatch.setattr(store, "delete_password", delete)
    if fault == "interrupt":
        assert "삭제 완료" in invoke("credentials", "clear")
    else:
        result = invoke("credentials", "clear", status=1)
        assert {
            "cleanup": "store_denied",
            "ignored": "clear_failed",
            "unverified": "clear_unverified",
        }[fault] in result
        assert "삭제 완료" not in result
    assert len(store.entries) == (2 if fault in {"cleanup", "ignored"} else 1)


def test_clear_environment_only_explains_removal(terminal, monkeypatch):
    invoke, _, store = terminal
    invoke("setup")
    before = store.entries.copy()
    monkeypatch.setenv("NAVER_MAIL_APP_PASSWORD", SECRET)
    output = invoke("credentials", "clear", "--env")
    assert "NAVER_MAIL_APP_PASSWORD" in output and "NAVER_MAIL_USERNAME" in output
    assert "부모 프로세스" in output and store.entries == before


def test_clear_legacy_requires_explicit_choice(terminal):
    invoke, _, store = terminal
    assert "config_missing" in invoke("credentials", "clear")
    assert "default" in store.entries
    invoke("setup", "--migrate")
    assert "삭제 완료" in invoke("credentials", "clear", "--legacy")
    assert "default" not in store.entries
    assert credentials.load_credentials().password == "legacy-secret"


def test_failed_legacy_migration_preserves_current_and_backup(terminal):
    invoke, _, store = terminal
    invoke("setup")
    invoke("config", "backup")
    path = settings.settings_path()
    previous = path.read_bytes()
    entries = store.entries.copy()
    store.failure = "denied"
    assert "store_denied" in invoke("setup", "--migrate", status=1)
    assert path.read_bytes() == path.with_name("config.backup.json").read_bytes() == previous
    assert entries == store.entries
