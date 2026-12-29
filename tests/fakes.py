from datetime import UTC, datetime
from email.message import EmailMessage

from imapclient.response_parser import parse_fetch_response


def network_marker(state):
    return state.with_suffix(".network")


def sample_mail(subject="프로젝트 일정", body="회의는 내일 오전 10시입니다."):
    mail = EmailMessage()
    mail["Subject"] = subject
    mail["From"] = "홍길동 <sender@example.com>"
    mail["To"] = "reader@naver.com"
    mail["Date"] = "Sat, 31 Oct 2026 09:00:00 +0900"
    mail.set_content(body)
    return mail.as_bytes()


class FakeIMAP:
    """No mutation methods exist: accidental writes make the tests fail."""

    def __init__(self):
        self.calls = []
        self.validity = 700
        self.uids = [11, 12, 13]
        self.raw = sample_mail()
        # A text-only BODYSTRUCTURE may end at the required line count.
        self.structure = b'("TEXT" "PLAIN" NIL NIL NIL "7BIT" 32 1)'
        self.disappeared = set()
        self.flags = ()
        self.search_error = None
        self.logged_out = False

    def factory(self, host, **kwargs):
        assert host == "imap.naver.com"
        assert kwargs["port"] == 993 and kwargs["ssl"] and kwargs["use_uid"]
        assert kwargs["ssl_context"].check_hostname
        timeout = kwargs["timeout"]
        if isinstance(timeout, (float, int)):
            assert timeout <= 20
        else:
            assert timeout.connect == 5 and timeout.read == 10
        return self

    def login(self, username, password):
        self.calls.append(("login", username))  # Password intentionally never recorded.

    def logout(self):
        self.logged_out = True

    def capabilities(self):
        self._cached_capabilities = (b"IMAP4REV1", b"LITERAL+")
        return self._cached_capabilities

    def select_folder(self, folder, readonly=False):
        assert readonly is True
        self.calls.append(("select", folder, readonly))
        return {b"UIDVALIDITY": self.validity, b"EXISTS": len(self.uids), b"READ-ONLY": True}

    def search(self, criteria, charset):
        self.calls.append(("search", criteria, charset))
        if self.search_error:
            raise self.search_error
        if "UID" in criteria:
            top = int(criteria[criteria.index("UID") + 1].split(":")[1])
            return [uid for uid in self.uids if uid <= top]
        return self.uids

    def fetch(self, uids, fields):
        self.calls.append(("fetch", list(uids), fields))
        assert all(
            field == "BODYSTRUCTURE" or "BODY.PEEK[" in field for field in fields if "BODY" in field
        )
        headers = any("HEADER.FIELDS" in field for field in fields)
        result = {}
        for uid in uids:
            if uid in self.disappeared:
                continue
            if headers:
                content = {b"BODY[HEADER.FIELDS (SUBJECT FROM TO DATE MESSAGE-ID)]<0>": self.raw}
            else:
                content = {b"BODY[]<0>": self.raw, b"RFC822.SIZE": len(self.raw)}
            if "BODYSTRUCTURE" in fields:
                assert len(fields) == 2 and headers
                response = b"1 (UID %d BODYSTRUCTURE %s)" % (uid, self.structure)
                content.update(parse_fetch_response([response])[uid])
            result[uid] = {
                **content,
                b"FLAGS": self.flags,
                b"INTERNALDATE": datetime(2026, 10, 31, tzinfo=UTC),
            }
        return result

    def list_folders(self):
        return [
            ((), b"/", "INBOX"),
            ((), b"/", "보관함"),
            ((b"\\Noselect",), b"/", "parent"),
            ((b"\\Sent",), b"/", "보낸메일함"),
            ((), b"/", "보관함/휴지통"),
            ((b"\\jUnK",), b"/", "Spam"),
            ((b"\\Trash",), b"/", "삭제 & 보관 "),
        ]
