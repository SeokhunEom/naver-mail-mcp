"""Exercise doctor through the CLI with synthetic external boundaries."""

import json
import sys

import imapclient
import pytest

from naver_mail import cli, settings
from tests.fakes import FakeIMAP


@pytest.fixture
def diagnose(monkeypatch, capsys, tmp_path):
    # Define the mail client subclass before tests replace its base with a factory.
    from naver_mail import mail  # noqa: F401

    monkeypatch.setattr(settings, "platform", "win32")
    monkeypatch.setattr(settings, "settings_path", lambda: tmp_path / "config.json")
    monkeypatch.setenv("NAVER_MAIL_USERNAME", "private-reader")
    monkeypatch.setenv("NAVER_MAIL_APP_PASSWORD", "private-secret")

    def run(*args, status=0):
        monkeypatch.setattr(sys, "argv", ["naver-mail", "doctor", *args])
        if status:
            with pytest.raises(SystemExit) as error:
                cli.main()
            assert error.value.code == status
        else:
            cli.main()
        out, err = capsys.readouterr()
        assert not err and "private" not in out
        return json.loads(out) if "--json" in args else out

    return run


def test_offline_environment_skips_settings_and_network(diagnose, monkeypatch):
    calls = []
    monkeypatch.setattr(imapclient, "IMAPClient", lambda *a, **kw: calls.append(1))
    settings.settings_path().write_text("private-broken")
    report = diagnose("--env", "--offline", "--json")
    assert report["ok"] and report["offline"]
    assert [(s["stage"], s["status"]) for s in report["steps"]] == [
        ("installation", "ok"),
        ("config", "skipped"),
        ("credentials", "ok"),
        ("tls", "skipped"),
        ("auth", "skipped"),
        ("read_only", "skipped"),
    ]
    assert not calls


@pytest.mark.parametrize(
    "failure,stage,code",
    [
        ("missing", "config", "config_missing"),
        ("broken", "config", "config_invalid"),
        ("denied", "credentials", "store_denied"),
        ("env", "credentials", "env_missing"),
        ("install", "installation", "install_failed"),
    ],
)
def test_local_failures(diagnose, monkeypatch, failure, stage, code):
    from importlib.metadata import PackageNotFoundError

    from naver_mail import credentials

    class Denied:
        def get_password(self, *args):
            raise PermissionError("private")

    def missing(name):
        raise PackageNotFoundError("private")

    monkeypatch.setattr(credentials, "_credential_store", Denied)
    args = ["--offline"]
    if failure == "denied":
        settings.activate(settings.Settings("private@naver.com", "a" * 32))
    elif failure == "broken":
        settings.settings_path().write_text("private")
    elif failure == "env":
        args.append("--env")
        monkeypatch.delenv("NAVER_MAIL_USERNAME")
    elif failure == "install":
        monkeypatch.setattr(cli, "version", missing)
    report = diagnose(*args, "--json", status=1)
    assert not report["ok"]
    (failed,) = [step for step in report["steps"] if step["status"] == "failed"]
    assert (failed["stage"], failed["code"]) == (stage, code)
    assert report["steps"][-1]["status"] == "skipped"
    output = diagnose(*args, status=1)
    assert f"[{code}]" in output and failed["message"] in output


@pytest.mark.parametrize(
    "failure,code,attempts",
    [
        ("tls", "tls_failed", 1),
        ("auth", "auth_failed", 1),
        ("read_only", "read_only_failed", 1),
        ("timeout", "connect_timeout", 2),
        ("temporary", None, 2),
        ("success", None, 1),
    ],
)
def test_online(diagnose, monkeypatch, failure, code, attempts):
    import ssl

    from imapclient.exceptions import LoginError

    connections = []

    class Probe(FakeIMAP):
        def factory(self, host, **kwargs):
            print("private noisy provider", file=sys.stderr)
            print("private search term")
            connections.append(host)
            super().factory(host, **kwargs)
            assert kwargs["ssl_context"].verify_mode == ssl.CERT_REQUIRED
            assert isinstance(kwargs["timeout"], imapclient.SocketTimeout)
            if failure == "tls":
                raise ssl.SSLError("private")
            if failure == "timeout" or (failure == "temporary" and len(connections) == 1):
                raise TimeoutError("private")
            return self

        def login(self, username, password):
            super().login(username, password)
            if failure == "auth":
                raise LoginError(password)

        def select_folder(self, folder, readonly=False):
            if failure == "read_only":
                raise RuntimeError("private folder and message")
            return super().select_folder(folder, readonly)

    client = Probe()
    monkeypatch.setattr(imapclient, "IMAPClient", client.factory)
    report = diagnose("--env", "--json", status=int(bool(code)))
    assert len(connections) == attempts
    assert report["ok"] == (code is None)
    if code:
        (failed,) = [s for s in report["steps"] if s["status"] == "failed"]
        assert failed["code"] == code
        assert failed["stage"] == ("tls" if failure == "timeout" else failure)
    else:
        assert report["steps"][-1]["status"] == "ok"
        assert "AI 연결 대상" in report["notice"]
    expected = [] if failure in {"tls", "timeout"} else [("login", "private-reader@naver.com")]
    if not code:
        expected.append(("select", "INBOX", True))
    assert client.calls == expected
    assert client.logged_out == bool(expected)


def test_doctor_rejects_read_write_response(diagnose, monkeypatch):
    class WritableInbox(FakeIMAP):
        def select_folder(self, folder, readonly=False):
            super().select_folder(folder, readonly)
            return {b"READ-WRITE": True}

    client = WritableInbox()
    monkeypatch.setattr(imapclient, "IMAPClient", client.factory)
    report = diagnose("--env", "--json", status=1)
    step = report["steps"][-1]
    assert not report["ok"]
    assert (step["stage"], step["status"], step["code"]) == (
        "read_only",
        "failed",
        "read_only_failed",
    )
    assert client.calls == [("login", "private-reader@naver.com"), ("select", "INBOX", True)]
    assert client.logged_out


def test_total_deadline_includes_local_store(diagnose, monkeypatch):
    from threading import Event

    from naver_mail import credentials, doctor

    unblock = Event()

    class Stalled:
        def get_password(self, *args):
            unblock.wait(3)
            return None

    settings.activate(settings.Settings("private@naver.com", "a" * 32))
    monkeypatch.setattr(credentials, "_credential_store", Stalled)
    monkeypatch.setattr(doctor, "TOTAL_SECONDS", 0.1)
    try:
        report = diagnose("--offline", "--json", status=1)
        assert report["steps"][2]["code"] == "diagnosis_timeout"
    finally:
        unblock.set()


def test_config_and_account_recovery(diagnose, monkeypatch):
    from naver_mail import credentials

    class Mismatch:
        def get_password(self, *args):
            return json.dumps({"username": "private-other", "password": "private-secret"})

    monkeypatch.setattr(credentials, "_credential_store", Mismatch)
    settings.settings_path().mkdir()
    assert "읽기 권한" in diagnose("--offline", status=1)
    settings.settings_path().rmdir()
    settings.activate(settings.Settings("private@naver.com", "a" * 32))
    assert "naver-mail setup" in diagnose("--offline", status=1)
