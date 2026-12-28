"""Copied into an isolated test process only; never shipped in either artifact.

Replace external boundaries before MailService captures IMAPClient's constructor.
The installed console script, CLI, MCP adapter and credential decoding stay real.
"""

import getpass
import json
import os
import socket
import sys
from pathlib import Path

import imapclient
from fixture_imap import FakeIMAP
from imapclient.exceptions import LoginError

from naver_mail import credentials, mail, settings

root = Path(__file__).parent
entry_file = root / "entry"
secret = "synthetic-secret"
if "setup" in sys.argv:
    sys.stdin.isatty = lambda: True
    getpass.getpass = lambda prompt: secret


class MemoryKeychain:
    def set_password(self, service, account, data):
        assert service == "local.codex.naver-mail" and account != "default"
        assert json.loads(data) == {"username": "reader@naver.com", "password": secret}
        entry_file.write_text(account)

    def get_password(self, service, account):
        assert service == "local.codex.naver-mail"
        if account != "default" and not entry_file.exists():
            return None
        assert account == "default" or account == entry_file.read_text()
        return json.dumps({"username": "reader@naver.com", "password": secret})

    def delete_password(self, service, account):
        assert service == "local.codex.naver-mail" and account == entry_file.read_text()
        entry_file.unlink()


def forbid_network(*args, **kwargs):
    raise AssertionError("Installed synthetic tests must not contact a network")


class InstalledIMAP(FakeIMAP):
    def fetch(self, uids, fields):
        if (root / "attachment").exists():
            self.structure = (
                b'(("TEXT" "PLAIN" NIL NIL NIL "7BIT" 32 1)'
                b'("APPLICATION" "OCTET-STREAM" NIL NIL NIL "BASE64" 8 NIL '
                b'("ATTACHMENT" ("FILENAME" "report.bin"))) "MIXED")'
            )
            if fields[0].startswith("BODY.PEEK[2]<0."):
                return {uid: {b"BODY[2]<0>": b"SGVsbG8A"} for uid in uids}
        return super().fetch(uids, fields)

    def list_folders(self):
        if (root / "ambiguous").exists():
            junk = "변경됨" if (root / "renamed").exists() else "스팸메일함"
            return [
                ((), b"/", "INBOX"),
                ((), b"/", "Spam"),
                ((), b"/", "긴" * 501),
                ((), b"/", junk),
                ((), b"/", "휴지통"),
                ((b"\\NoSelect",), b"/", "parent"),
            ]
        return super().list_folders()

    def login(self, username, password):
        expected = ("reader@naver.com", secret)
        if (root / "expect_environment").exists():
            expected = ("temporary@naver.com", "environment-secret")
        if (username, password) != expected:
            raise LoginError(password)
        super().login(username, password)


class SyntheticWinCred:
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

    @staticmethod
    def CredWrite(record, flags):
        assert record["Type"] == 1 and record["Persist"] == 2 and flags == 0
        service, entry = record["TargetName"].split("/")
        assert service == "naver-mail-mcp" and len(entry) == 32
        assert json.loads(record["CredentialBlob"]) == {
            "username": "reader@naver.com",
            "password": secret,
        }
        entry_file.write_text(entry)

    @staticmethod
    def CredDelete(target, kind, flags):
        SyntheticWinCred.check_target(target, kind, flags)
        entry_file.unlink()

    @staticmethod
    def check_target(target, kind, flags):
        if not entry_file.exists():
            error = OSError()
            error.winerror = 1168
            raise error
        assert target == "naver-mail-mcp/" + entry_file.read_text() and kind == 1 and flags == 0

    @staticmethod
    def CredRead(target, kind, flags):
        SyntheticWinCred.check_target(target, kind, flags)
        data = json.dumps({"username": "reader@naver.com", "password": secret})
        return {"CredentialBlob": data.encode("utf-16-le")}


class SyntheticBus:
    """Exercise the installed SecretStorage and Jeepney clients without a session."""

    def close(self):
        pass

    def send_and_get_reply(self, message, *, timeout):
        from jeepney import HeaderFields, new_error, new_method_return

        fields = message.header.fields
        method = fields[HeaderFields.member]
        if method == "StartServiceByName":
            assert message.body == ("org.freedesktop.secrets", 0)
            (root / "active").touch()
            return new_method_return(message, "u", (1,))
        if method == "GetNameOwner":
            if not (root / "active").exists():
                return new_error(message, "org.freedesktop.DBus.Error.NameHasNoOwner")
            assert message.body[0] in {"org.gnome.keyring", "org.freedesktop.secrets"}
            return new_method_return(message, "s", (":1.45",))
        assert fields[HeaderFields.destination] == ":1.45"
        login = "/org/freedesktop/secrets/collection/login"
        item = login + "/1"
        if method == "Get":
            assert fields[HeaderFields.path] in (login, item)
            locked = (root / "store_locked").exists()
            value = ("b", locked) if message.body[1] == "Locked" else ("s", "Login")
            return new_method_return(message, "v", (value,))
        if method == "OpenSession":
            if message.body[0] != "plain":
                return new_error(message, "org.freedesktop.DBus.Error.NotSupported")
            return new_method_return(message, "vo", (("s", ""), "/session"))
        if method == "CreateItem":
            props, blob, replace = message.body
            attrs = props["org.freedesktop.Secret.Item.Attributes"][1]
            assert attrs["service"] == "naver-mail-mcp" and not replace
            assert blob[2] == b""
            with (root / "keyrings/login.keyring").open("ab") as stream:
                stream.write(b" ".join(name.encode() for name in attrs))
            self.entry = attrs["entry"]
            return new_method_return(message, "oo", (item, "/"))
        if method == "SetSecret":
            assert json.loads(message.body[0][2]) == {
                "username": "reader@naver.com",
                "password": secret,
            }
            entry_file.write_text(self.entry)
            return new_method_return(message)
        if method == "Delete":
            assert fields[HeaderFields.path] == item
            entry_file.unlink()
            return new_method_return(message, "o", ("/",))
        if method == "SearchItems":
            if not entry_file.exists():
                return new_method_return(message, "ao", ([],))
            assert message.body[0] == {"service": "naver-mail-mcp", "entry": entry_file.read_text()}
            return new_method_return(message, "ao", ([item],))
        if method == "GetSecret":
            data = json.dumps({"username": "reader@naver.com", "password": secret}).encode()
            return new_method_return(message, "(oayays)", (("/session", b"", data, "text/plain"),))
        raise AssertionError(method)


if (root / "linux").exists():
    import secretstorage

    settings.platform = "linux"
    os.environ["XDG_CONFIG_HOME"] = str(root / "사용자 설정")
    os.environ["XDG_DATA_HOME"] = str(root)
    if (root / "store_session").exists():
        os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    else:
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/synthetic"
    os.environ.pop("PYTHON_KEYRING_BACKEND", None)
    (root / "keyrings").mkdir(exist_ok=True)
    (root / "keyrings/login.keyring").write_bytes(b"GnomeKeyring\n\r\0\n")
    secretstorage.dbus_init = SyntheticBus
elif (root / "windows").exists():
    if sys.platform == "win32":
        import win32cred

        assert win32cred.CRED_TYPE_GENERIC == 1 and win32cred.CRED_PERSIST_LOCAL_MACHINE == 2
    settings.platform = "win32"
    os.environ["APPDATA"] = str(root / "사용자 설정")
    sys.modules["win32cred"] = SyntheticWinCred
else:
    settings.platform = "darwin"
    settings.settings_path = lambda: root / "user" / "config.json"
    credentials._credential_store = MemoryKeychain


mail.IMAPClient = imapclient.IMAPClient = InstalledIMAP().factory
socket.create_connection = forbid_network
(root / "ready").touch(exist_ok=False)
