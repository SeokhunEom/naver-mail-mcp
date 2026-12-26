"""CLI against a synthetic login collection and isolated XDG directories."""

import getpass
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from naver_mail import cli, mail, settings
from tests.fakes import FakeIMAP

SECRET = "synthetic-secret"


@pytest.fixture
def desktop(tmp_path, monkeypatch, capsys):
    if sys.platform != "linux":
        pytest.importorskip("secretstorage")
    import jeepney.io.blocking
    import secretstorage

    root = tmp_path / "사용자 설정"
    monkeypatch.setattr(settings, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(root))
    monkeypatch.setenv("XDG_DATA_HOME", str(root))
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/synthetic")
    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)
    keyring = root / "keyrings/login.keyring"
    keyring.parent.mkdir(parents=True)
    keyring.write_bytes(b"GnomeKeyring\n\r\0\n")
    bus = Mock()
    bus.GetNameOwner.return_value = (":1.45",)
    monkeypatch.setattr(jeepney.io.blocking, "Proxy", Mock(return_value=bus))
    monkeypatch.setattr(secretstorage, "dbus_init", Mock())
    entries = {}

    def create(label, attributes, secret):
        key = attributes["service"], attributes["entry"]
        assert key not in entries
        item = Mock()
        item.get_secret.return_value = secret
        item.delete.side_effect = lambda: entries.pop(key)
        entries[key] = item
        return item

    collection = Mock()
    collection.create_item.side_effect = create
    collection.search_items.side_effect = lambda attrs: iter(
        [entries[(attrs["service"], attrs["entry"])]]
        if (attrs["service"], attrs["entry"]) in entries
        else []
    )
    monkeypatch.setattr(secretstorage, "Collection", Mock(return_value=collection))
    monkeypatch.setattr(mail, "IMAPClient", FakeIMAP().factory)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: SECRET)
    monkeypatch.setattr(sys, "argv", ["naver-mail", "setup"])

    def setup(user, error=None):
        monkeypatch.setattr("builtins.input", lambda prompt: user)
        if error:
            with pytest.raises(SystemExit) as exc:
                cli.main()
            assert error in str(exc.value) and SECRET not in str(exc.value)
        else:
            cli.main()
        out, err = capsys.readouterr()
        assert SECRET not in out + err

    return SimpleNamespace(
        setup=setup,
        path=root / "naver-mail-mcp/config.json",
        entries=entries,
        collection=collection,
        bus=bus,
        keyring=keyring,
    )


def test_linux_replaces_verified_account(desktop):
    for user in ("first", "second"):
        desktop.setup(user)
        raw = desktop.path.read_text()
        data = json.loads(raw)
        assert SECRET not in raw and data["source"] == "linux-gnome-keyring"
        assert data["username"] == user + "@naver.com"
        assert set(desktop.entries) == {("naver-mail-mcp", data["entry"])}


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        ("session", "store_session"),
        ("disconnect", "store_session"),
        ("missing", "store_unavailable"),
        ("locked", "store_locked"),
        ("denied", "store_denied"),
        ("backend", "store_unsafe"),
        ("provider", "store_unsafe"),
        ("plaintext", "store_unsafe"),
        ("interrupt", "작업이 중단"),
        ("readback", "store_missing"),
    ],
)
def test_linux_failed_replacement_preserves_account(desktop, monkeypatch, failure, code):
    import secretstorage

    desktop.setup("first")
    original = desktop.path.read_bytes(), desktop.entries.copy()
    monkeypatch.setenv("NAVER_MAIL_USERNAME", "temporary")
    monkeypatch.setenv("NAVER_MAIL_APP_PASSWORD", SECRET)
    if failure == "session":
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS")
    elif failure == "disconnect":
        secretstorage.dbus_init.side_effect = FileNotFoundError(SECRET)
    elif failure == "missing":
        secretstorage.Collection.side_effect = secretstorage.ItemNotFoundException(SECRET)
    elif failure == "locked":
        desktop.collection.ensure_not_locked.side_effect = secretstorage.LockedException(SECRET)
    elif failure == "denied":
        desktop.collection.create_item.side_effect = secretstorage.PromptDismissedException(SECRET)
    elif failure == "backend":
        monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyrings.alt.file.PlaintextKeyring")
    elif failure == "provider":
        desktop.bus.GetNameOwner.side_effect = lambda name: (name,)
    elif failure == "plaintext":
        desktop.keyring.write_bytes(b"[keyring]")
    else:
        search = desktop.collection.search_items
        # Let cleanup find the newly written item.
        real_create = desktop.collection.create_item.side_effect

        def create(*args):
            item = real_create(*args)
            search.side_effect = [
                KeyboardInterrupt() if failure == "interrupt" else iter([]),
                iter([item]),
            ]
            return item

        desktop.collection.create_item.side_effect = create
    desktop.setup("second", code)
    assert (desktop.path.read_bytes(), desktop.entries) == original
