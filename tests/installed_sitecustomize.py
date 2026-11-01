"""Copied into an isolated test process only; never shipped in either artifact.

Replace external boundaries before MailService captures IMAPClient's constructor.
The installed console script, CLI, MCP adapter and credential decoding stay real.
"""

import json
import socket
from pathlib import Path

import imapclient
from fixture_imap import FakeIMAP

from naver_mail import credentials


class MemoryKeychain:
    def get_password(self, service, account):
        assert service == "local.codex.naver-mail"
        assert account == "default"
        return json.dumps({"username": "reader@naver.com", "password": "synthetic-secret"})


def forbid_network(*args, **kwargs):
    raise AssertionError("Installed synthetic tests must not contact a network")


credentials._keychain = MemoryKeychain
imapclient.IMAPClient = FakeIMAP().factory
socket.create_connection = forbid_network
Path(__file__).with_name("ready").touch(exist_ok=False)
