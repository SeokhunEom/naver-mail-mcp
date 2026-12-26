"""Exercise the CLI with an isolated Windows profile and synthetic WinCred API."""

import getpass
import json
import sys

import pytest

from naver_mail import cli, credentials, mail, settings
from tests.fakes import FakeIMAP

SECRET = "synthetic-secret"


class WindowsError(Exception):
    @property
    def winerror(self):
        return self.args[0]


class WinCred:
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

    def __init__(self):
        self.entries = {}

    def CredWrite(self, record, flags):
        assert record["Type"] == 1 and record["Persist"] == 2 and flags == 0
        self.entries[record["TargetName"]] = {
            "CredentialBlob": record["CredentialBlob"].encode("utf-16-le")
        }

    def CredRead(self, target, kind, flags):
        assert kind == 1 and flags == 0
        return self.entries[target]

    def CredDelete(self, target, kind, flags):
        assert kind == 1 and flags == 0
        if target not in self.entries:
            raise WindowsError(1168, "CredDelete", SECRET)
        del self.entries[target]


@pytest.fixture
def windows(tmp_path, monkeypatch, capsys):
    store = WinCred()
    monkeypatch.setitem(sys.modules, "keyring.backends.macOS", None)
    monkeypatch.setitem(sys.modules, "win32cred", store)
    monkeypatch.setattr(settings, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "사용자 설정"))
    monkeypatch.setattr(mail, "IMAPClient", FakeIMAP().factory)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: SECRET)

    def setup(user, error=None):
        monkeypatch.setattr(sys, "argv", ["naver-mail", "setup"])
        monkeypatch.setattr("builtins.input", lambda prompt: user)
        if error:
            with pytest.raises(SystemExit) as exc:
                cli.main()
            assert f"[{error}]" in str(exc.value) and SECRET not in str(exc.value)
        else:
            cli.main()
        out, err = capsys.readouterr()
        assert SECRET not in out + err and "키체인" not in out + err

    return setup, store, tmp_path / "사용자 설정/naver-mail-mcp/config.json"


def test_windows_replaces_only_the_active_account(windows):
    setup, store, path = windows
    store.entries["other"] = {}
    for user in ("first", "second"):
        setup(user)
        data = json.loads(path.read_text())
        assert data["source"] == "windows-credential-manager" and SECRET not in path.read_text()
        assert set(store.entries) == {"other", "naver-mail-mcp/" + data["entry"]}
        assert credentials.load_credentials() == credentials.Credentials(
            user + "@naver.com", SECRET
        )


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (5, "store_denied"),
        (1168, "store_missing"),
        (1312, "store_unavailable"),
        (b"\xff", "store_invalid"),
        pytest.param(b"a\x00" * 584 + b"\xff", "store_invalid", id="decode-offset-1168"),
        (b"", "store_invalid"),
        (13, "store_invalid"),
    ],
)
def test_windows_readback_failure_preserves_account(windows, monkeypatch, failure, code):
    setup, store, path = windows
    setup("first")
    original = path.read_bytes(), store.entries.copy()

    def fail(*args):
        if isinstance(failure, bytes):
            return {"CredentialBlob": failure}
        raise WindowsError(failure, "CredRead", SECRET)

    with monkeypatch.context() as patch:
        patch.setattr(store, "CredRead", fail)
        setup("second", code)
    assert (path.read_bytes(), store.entries) == original
    assert credentials.load_credentials().username == "first@naver.com"


def test_windows_has_no_legacy_fallback(windows, monkeypatch):
    from naver_mail.errors import MailError

    with pytest.raises(MailError, match="config_missing"):
        credentials.load_credentials()
    monkeypatch.setattr(sys, "argv", ["naver-mail", "setup", "--migrate"])
    with pytest.raises(SystemExit, match="macOS"):
        cli.main()


def test_windows_hidden_input_failure(windows, monkeypatch):
    setup, store, path = windows

    def unavailable(prompt):
        raise OSError(SECRET)

    monkeypatch.setattr(getpass, "getpass", unavailable)
    setup("reader", "hidden_input_failed")
    assert not store.entries and not path.exists()


def test_windows_can_recover_when_previous_entry_was_removed(windows):
    setup, store, _ = windows
    setup("reader")
    store.entries.clear()
    setup("reader")
    assert credentials.load_credentials().username == "reader@naver.com"
