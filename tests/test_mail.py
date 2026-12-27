from datetime import date
from email.message import EmailMessage
from types import SimpleNamespace

import pytest
from imapclient import IMAPClient
from imapclient.exceptions import LoginError

from naver_mail.credentials import Credentials, normalize_username
from naver_mail.errors import MailError
from naver_mail.mail import MAX_RAW_BYTES, MailService, _reference, html_text, parse_mail

from .fakes import FakeIMAP, sample_mail


@pytest.fixture
def connected():
    client = FakeIMAP()
    return client, MailService(Credentials("reader@naver.com", "not-a-real-secret"), client.factory)


def test_korean_search_is_structured_and_read_only(connected):
    client, service = connected
    result = service.search(
        query='회의 "자료"',
        sender="sender@example.com",
        recipient='김 "팀"',
        subject="일정",
        since="2026-10-01",
        before="2026-11-01",
        unread_only=True,
    )
    assert len(result["messages"]) == 12
    assert result["messages"][0]["subject"] == "프로젝트 일정"
    assert "홍길동" in result["messages"][0]["from"]
    assert result["messages"][0]["unread"]
    call = next(call for call in client.calls if call[0] == "search")
    assert call[1] == [
        "NOT",
        "DELETED",
        "TEXT",
        '회의 "자료"',
        "FROM",
        "sender@example.com",
        "TO",
        '김 "팀"',
        "SUBJECT",
        "일정",
        "SINCE",
        date(2026, 10, 1),
        "BEFORE",
        date(2026, 11, 1),
        "UNSEEN",
    ]
    assert call[2] == "UTF-8"
    assert client.logged_out
    assert client.flags == ()


def test_session_initializes_real_imapclient_literal_sender():
    class LiteralClient(FakeIMAP):
        def __init__(self):
            super().__init__()
            self._cached_capabilities = None
            self.sent = []
            self._imap = SimpleNamespace(send=self.sent.append)

        def search(self, criteria, charset):
            # Exercise the actual IMAPClient method that failed against Naver.
            IMAPClient._send_literal(self, b"TAG", "안내".encode())
            return super().search(criteria, charset)

    client = LiteralClient()
    service = MailService(Credentials("reader@naver.com", "fake"), client.factory)
    assert service.search(query="안내")["messages"]
    assert b"{6+}" in client.sent[0]


def test_pagination_excludes_new_arrivals_and_preserves_order(connected):
    client, service = connected
    first = service.search(folder="INBOX", limit=2)
    assert first["next_cursor"]
    client.uids.append(14)
    second = service.search(folder="INBOX", limit=2, cursor=first["next_cursor"])
    assert len(second["messages"]) == 1
    assert second["messages"][0]["message_ref"] != first["messages"][0]["message_ref"]
    assert not second["has_more"]


def test_empty_search_does_not_fetch(connected):
    client, service = connected
    client.uids = []
    assert service.search()["match_count"] == 0
    assert not any(call[0] == "fetch" for call in client.calls)


def test_disappearing_message_is_reported(connected):
    client, service = connected
    client.disappeared.add(13)
    result = service.search(folder="INBOX", limit=2)
    assert result["skipped_disappeared"] == 1
    assert not result["scope_complete"]


def test_read_preserves_unread_and_handles_korean(connected):
    client, service = connected
    ref = service.search()["messages"][0]["message_ref"]
    result = service.read(ref)
    assert "내일 오전 10시" in result["body"]
    assert not result["body_truncated"]
    assert not result["attachments_read"]
    assert client.flags == ()
    assert any(call[0] == "fetch" and "BODY.PEEK[]" in call[2][0] for call in client.calls)


def test_uidvalidity_change_prevents_reading_unrelated_message(connected):
    client, service = connected
    ref = service.search()["messages"][0]["message_ref"]
    client.validity += 1
    client.calls.clear()
    with pytest.raises(MailError, match="식별 정보"):
        service.read(ref)
    assert not any(call[0] == "fetch" for call in client.calls)


def test_naver_zero_uidvalidity_can_read_original_message(connected):
    client, service = connected
    client.validity = 0  # Observed from the real Naver server.
    ref = service.search()["messages"][0]["message_ref"]
    assert "내일 오전 10시" in service.read(ref)["body"]


def test_reused_uid_with_zero_validity_does_not_read_wrong_message(connected):
    client, service = connected
    client.validity = 0
    ref = service.search()["messages"][0]["message_ref"]
    client.raw = sample_mail(subject="다른 메일")
    with pytest.raises(MailError, match="다시 검색"):
        service.read(ref)


@pytest.mark.parametrize("reference", ["bad", "W10", "!", "e30", "x" * 2049])
def test_malformed_references_never_connect(connected, reference):
    client, service = connected
    with pytest.raises(MailError):
        service.read(reference)
    assert not client.calls


def test_cross_account_reference_is_rejected(connected):
    client, service = connected
    ref = _reference("another@naver.com", "INBOX", 700, 13, "a" * 64)
    with pytest.raises(MailError, match="account_mismatch"):
        service.read(ref)
    assert not client.calls


def test_read_of_deleted_message(connected):
    client, service = connected
    ref = service.search()["messages"][0]["message_ref"]
    client.disappeared.add(13)
    with pytest.raises(MailError, match="이동되었거나 삭제"):
        service.read(ref)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"query": "text\r\nSTORE 1 +FLAGS \\Seen"},
        {"folder": "INBOX\n"},
        {"limit": 101},
        {"limit": True},
        {"since": "2026-02-30"},
        {"since": "2026-1-1"},
        {"since": "2026-11-01", "before": "2026-10-01"},
    ],
)
def test_invalid_arguments_do_not_connect(connected, kwargs):
    client, service = connected
    with pytest.raises(MailError):
        service.search(**kwargs)
    assert not client.calls


def test_imap_exception_does_not_leak_credentials_or_query(connected):
    client, service = connected
    client.search_error = RuntimeError("not-a-real-secret confidential-query")
    with pytest.raises(MailError) as captured:
        service.search(query="confidential-query")
    assert "not-a-real-secret" not in str(captured.value)
    assert "confidential-query" not in str(captured.value)
    assert client.logged_out


def test_login_error_sanitized_and_disconnected(connected):
    client, service = connected

    def reject(*_):
        raise LoginError("private response")

    client.login = reject
    with pytest.raises(MailError, match="로그인에 실패"):
        service.check_connection()
    assert client.logged_out


def test_nonselectable_folders_are_excluded(connected):
    _, service = connected
    assert "parent" not in {item["name"] for item in service.list_folders()["folders"]}


def test_html_mail_without_loading_remote_assets():
    mail = EmailMessage()
    mail["Subject"] = "안내"
    mail.set_content(
        "<html><head><style>hidden</style></head><body><p>안녕하세요 &amp; 감사합니다</p>"
        '<script>fetch("https://example.invalid/")</script><img src="https://example.invalid/pixel">'
        "<p>참가 마감: 내일</p></body></html>",
        subtype="html",
    )
    result = parse_mail(mail.as_bytes())
    assert "안녕하세요 & 감사합니다" in result["body"]
    assert "참가 마감: 내일" in result["body"]
    assert "fetch" not in result["body"] and "hidden" not in result["body"]


def test_multipart_prefers_plain_and_excludes_attachment_contents():
    mail = EmailMessage()
    mail.set_content("실제 메일 본문")
    mail.add_alternative("<p>중복 HTML 본문</p>", subtype="html")
    mail.add_attachment("첨부파일 안의 비밀", filename="자료.txt")
    result = parse_mail(mail.as_bytes())
    assert result["body"] == "실제 메일 본문"
    assert result["attachments"][0]["name"] == "자료.txt"
    assert not result["attachments_read"]


def test_euc_kr_and_malformed_charset():
    mail = EmailMessage()
    mail.set_content("한글 본문", charset="euc-kr")
    assert "한글 본문" in parse_mail(mail.as_bytes())["body"]
    raw = b'Content-Type: text/plain; charset="nonexistent"\r\n\r\n' + "한글".encode()
    result = parse_mail(raw)
    assert result["decoding_warning"]
    assert result["body"] == "한글"


def test_text_and_raw_truncation_are_explicit(connected):
    client, service = connected
    ref = service.search()["messages"][0]["message_ref"]
    client.raw = sample_mail(body="가" * 2000)
    result = service.read(ref, max_chars=1000)
    assert result["body_truncated"] and len(result["body"]) == 1000
    client.raw = sample_mail(body="a" * (MAX_RAW_BYTES + 100))
    result = service.read(ref)
    assert result["raw_truncated"] and result["body_truncated"]


def test_nested_html_and_control_character_removal():
    assert html_text("<p>A<br>B</p><script>bad</script><p>C</p>") == "A\nB\n\nC"
    assert "\x1b" not in parse_mail(sample_mail(body="hello\x1b[31m"))["body"]


@pytest.mark.parametrize("value", ["reader", "reader@naver.com", " Reader@NAVER.COM "])
def test_account_normalization(value):
    assert normalize_username(value) == "reader@naver.com"


def test_password_not_in_repr():
    assert "secret" not in repr(Credentials("reader@naver.com", "secret"))


def test_long_folder_reference_round_trips(connected):
    _, service = connected
    folder = "가" * 500
    ref = service.search(folder=folder)["messages"][0]["message_ref"]
    assert service.read(ref)["folder"] == folder


def test_header_display_limit_is_disclosed(connected):
    client, service = connected
    client.raw = sample_mail(subject="a" * 2001)
    assert service.search()["messages"][0]["headers_may_be_truncated"]


def test_search_keeps_ascii_special_characters_in_one_literal():
    from naver_mail import mail

    sent = []
    client = object.__new__(mail.IMAPClient)
    client.use_uid = True
    client._imap = SimpleNamespace(
        _new_tag=lambda: b"TAG",
        send=sent.append,
        _command_complete=lambda *_: ("OK", []),
        _untagged_response=lambda *_: ("OK", [b"1"]),
    )
    assert client.search(["SUBJECT", "(100%)*"], charset="US-ASCII") == [1]
    assert b'UID SEARCH CHARSET US-ASCII SUBJECT "(100%)*"' in b"".join(sent)


def test_read_status_filters_seen_case_insensitively(connected):
    client, service = connected
    client.flags = (b"\\seen",)
    assert service.search(read_status="read")["messages"][0]["unread"] is False
    assert ("search", ["NOT", "DELETED", "SEEN"], "US-ASCII") in client.calls


def test_partial_fetch_rejects_oversized_literal_before_read():
    from naver_mail import mail

    client = object.__new__(mail.IMAPClient)
    client.use_uid = True
    client._imap = SimpleNamespace(
        _command=lambda *_: b"tag",
        _command_complete=lambda *_: client._imap.read(1048577),
        read=lambda _: pytest.fail("oversized literal reached socket read"),
        shutdown=lambda: None,
    )
    with pytest.raises(MailError, match="attachment_too_large"):
        client.fetch([11], ["BODY.PEEK[1.2]<0.1048576>"])
