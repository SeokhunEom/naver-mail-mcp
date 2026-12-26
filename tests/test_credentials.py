import json

import pytest

from naver_mail import credentials, settings
from naver_mail.credentials import Credentials, store_error_detail
from naver_mail.errors import MailError


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "platform", "darwin")
    monkeypatch.setattr(settings, "settings_path", lambda: tmp_path / "config.json")


def test_keychain_error_exposes_only_osstatus():
    inner = Exception(-25308, "secret credential and private text")
    outer = RuntimeError("private text")
    outer.__cause__ = inner
    detail = store_error_detail(outer)
    assert "-25308" in detail
    assert "private" not in detail and "secret" not in detail


def test_credentials_use_keychain_roundtrip_not_plaintext(monkeypatch):
    class MemoryKeychain:
        def set_password(self, service, account, data):
            assert service == "local.codex.naver-mail" and account == "test-entry"
            self.data = data

        def get_password(self, service, account):
            return self.data

    keychain = MemoryKeychain()
    monkeypatch.setattr(credentials, "_credential_store", lambda: keychain)
    expected = Credentials("reader@naver.com", "not-real")
    credentials.save_credentials(expected, "test-entry")
    assert credentials.read_entry("test-entry") == expected


@pytest.mark.parametrize(
    "raw", [None, "invalid", "{}", "[]", json.dumps({"username": "reader", "password": 5})]
)
def test_missing_or_malformed_credentials_are_sanitized(monkeypatch, raw):
    class InvalidKeychain:
        def get_password(self, *_):
            return raw

    monkeypatch.setattr(credentials, "_credential_store", InvalidKeychain)
    with pytest.raises(MailError):
        credentials.load_credentials()
