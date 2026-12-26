"""Copied into an isolated test process only; never shipped in either artifact.

Replace external boundaries before MailService captures IMAPClient's constructor.
The installed console script, CLI, MCP adapter and credential decoding stay real.
"""

import getpass
import json
import socket
import sys
from pathlib import Path

import imapclient
from fixture_imap import FakeIMAP
from imapclient.exceptions import LoginError

from naver_mail import credentials, settings

root = Path(__file__).parent
settings.settings_path = lambda: root / "user" / "config.json"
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
        expected = entry_file.read_text() if entry_file.exists() else "default"
        assert account == expected
        return json.dumps({"username": "reader@naver.com", "password": secret})


def forbid_network(*args, **kwargs):
    raise AssertionError("Installed synthetic tests must not contact a network")


class InstalledIMAP(FakeIMAP):
    def login(self, username, password):
        expected = ("reader@naver.com", secret)
        if (root / "expect_environment").exists():
            expected = ("temporary@naver.com", "environment-secret")
        if (username, password) != expected:
            raise LoginError(password)
        super().login(username, password)


credentials._keychain = MemoryKeychain
imapclient.IMAPClient = InstalledIMAP().factory
socket.create_connection = forbid_network
(root / "ready").touch(exist_ok=False)
