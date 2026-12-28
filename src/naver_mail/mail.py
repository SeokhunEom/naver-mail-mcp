"""Bounded, UID-based, read-only IMAP access. No SMTP or mutation operations."""

import base64
import hashlib
import json
import re
import ssl
from collections.abc import Callable
from contextlib import contextmanager, suppress
from datetime import date, datetime
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from time import monotonic
from typing import NamedTuple

import imapclient
from imapclient.exceptions import LoginError

from .attachments import list_parts, validate_selection
from .contracts import (
    DEFAULT_CHARS,
    DEFAULT_PAGE,
    MAX_CHARS,
    MAX_PAGE,
    MAX_RAW_BYTES,
    MAX_REFERENCE,
    ReadStatus,
)
from .credentials import Credentials, load_credentials
from .downloads import Download, receive, save_attachment, too_large
from .errors import MailError
from .folders import folder_scope
from .pagination import PER_FOLDER, Candidate, CursorStore, Results, mismatch, resolve_scope
from .settings import Exclusions, download_settings

SEARCH_TIMEOUT = 60
MAX_HEADER_BYTES = 32 * 1024
HEADER_SECTION = "HEADER.FIELDS (SUBJECT FROM TO DATE MESSAGE-ID)"


def imap_connector(factory: type[imapclient.IMAPClient]) -> Callable[[], imapclient.IMAPClient]:
    """Share one verified TLS context across attempts for this connection."""
    context = ssl.create_default_context()

    def connect() -> imapclient.IMAPClient:
        return factory(
            "imap.naver.com",
            port=993,
            ssl=True,
            ssl_context=context,
            use_uid=True,
            # IMAPClient 3.0.1 accepts SocketTimeout despite its float annotation.
            timeout=imapclient.SocketTimeout(connect=5, read=10),  # ty: ignore[invalid-argument-type]
        )

    return connect


class IMAPClient(imapclient.IMAPClient):
    """Complete IMAPClient 3.0.1 quoting for our flat SEARCH criteria."""

    def fetch(self, messages, data, modifiers=None):
        # imaplib allocates literals before IMAPClient returns the parsed FETCH.
        # Bound even a server that ignores the requested partial section range.
        partial = None
        if isinstance(data, list) and len(data) == 1 and isinstance(data[0], str):
            partial = re.fullmatch(r"BODY\.PEEK\[[0-9.]+\]<\d+\.(\d+)>", data[0])
        if not partial:
            return super().fetch(messages, data, modifiers)
        remaining = int(partial[1])
        read = self._imap.read

        def bounded_read(size):
            nonlocal remaining
            if size > remaining:
                with suppress(Exception):
                    self.shutdown()
                raise too_large()
            remaining -= size
            return read(size)

        self._imap.read = bounded_read
        try:
            return super().fetch(messages, data, modifiers)
        finally:
            self._imap.read = read

    def _raw_command(self, command, args, uid=True):
        if command == b"SEARCH":
            # The SDK already escapes quotes/backslashes and sends UTF-8 as literals.
            # Other atom specials in single words would be sent as IMAP syntax.
            args = [
                b'"' + item + b'"'
                if item.isascii() and not item.startswith(b'"') and re.search(rb"[(){%*]", item)
                else item
                for item in args
            ]
        return super()._raw_command(command, args, uid=uid)


def clean(value: str, limit: int = 4000) -> str:
    # Keep line breaks and tabs, remove terminal control characters.
    return "".join(c for c in value if c in "\n\t" or ord(c) >= 32 and ord(c) != 127)[:limit]


def validate_text(value: str, name: str, limit: int = 500, empty: bool = True) -> str:
    if not isinstance(value, str) or len(value) > limit or (not empty and not value):
        raise MailError(f"{name}: 올바른 길이의 문자열을 입력해 주세요.", code="invalid_input")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise MailError(f"{name}: 제어 문자는 사용할 수 없습니다.", code="invalid_input")
    return value


def integer(value: int, name: str, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise MailError(
            f"{name}: {minimum}~{maximum} 범위의 정수를 입력해 주세요.", code="invalid_input"
        )
    return value


def calendar_date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        raise MailError(
            "날짜는 YYYY-MM-DD 형식의 실제 날짜여야 합니다.", code="invalid_input"
        ) from None


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "head", "template"}:
            self.hidden.append(tag)
        if not self.hidden and tag in {"br", "p", "div", "li", "tr", "h1", "h2", "hr"}:
            self.parts.append("\n")
        if not self.hidden and tag in {"td", "th"}:
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag in {"p", "div", "li", "tr", "h1", "h2"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def html_text(value: str) -> str:
    parser = _HTMLText()
    parser.feed(value)
    text = "".join(parser.parts)
    return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", text).strip()


def parse_mail(raw: bytes, max_chars: int = DEFAULT_CHARS) -> dict:
    message = BytesParser(policy=policy.default).parsebytes(raw)
    headers = {}
    clipped = False
    for key, field, limit in (
        ("subject", "Subject", 2000),
        ("from", "From", 2000),
        ("to", "To", 4000),
        ("date_header", "Date", 200),
        ("message_id", "Message-ID", 2000),
    ):
        value = str(message.get(field, ""))
        headers[key] = clean(value, limit)
        clipped |= len(value) > limit
    body = message.get_body(preferencelist=("plain", "html"))
    text = ""
    decoding_warning = False
    if body is not None:
        payload = body.get_payload(decode=True) or b""
        if not isinstance(payload, bytes):
            raise MailError("본문 형식을 해석할 수 없습니다.", code="decode_failed")
        charset = body.get_content_charset() or "utf-8"
        try:
            text = payload.decode(charset)
        except (LookupError, UnicodeError):
            text = payload.decode("utf-8", errors="replace")
            decoding_warning = True
        if body.get_content_type() == "text/html":
            text = html_text(text)
    attachments = []
    for part in message.iter_attachments():
        if part.get_content_disposition() == "attachment" or part.get_filename():
            attachments.append(
                {
                    "name": clean(str(part.get_filename() or "(unnamed)"), 500),
                    "content_type": clean(part.get_content_type(), 100),
                }
            )
            if len(attachments) >= 50:
                break
    cleaned = clean(text, len(text)).strip()
    return {
        **headers,
        "headers_may_be_truncated": clipped,
        "body": cleaned[:max_chars],
        "body_truncated": len(cleaned) > max_chars,
        "body_available": body is not None,
        "decoding_warning": decoding_warning,
        "attachments": attachments,
        "attachments_read": False,
    }


def _mail_identity(parsed: dict) -> str:
    headers = [parsed[k] for k in ("message_id", "subject", "from", "to", "date_header")]
    return hashlib.sha256(json.dumps(headers).encode()).hexdigest()


def _reference(account: str, folder: str, validity: int, uid: int, identity: str = "") -> str:
    data = [2, hashlib.sha256(account.encode()).hexdigest()[:24], folder, validity, uid, identity]
    return (
        base64.urlsafe_b64encode(json.dumps(data, ensure_ascii=False).encode()).decode().rstrip("=")
    )


class MessageReference(NamedTuple):
    account_hash: str
    folder: str
    validity: int
    uid: int
    identity: str


def _decode_reference(reference: str) -> MessageReference:
    try:
        validate_text(reference, "message_ref", MAX_REFERENCE, empty=False)
        data = json.loads(
            base64.b64decode(
                reference + "=" * (-len(reference) % 4),
                altchars=b"-_",
                validate=True,
            )
        )
        version, account_hash, folder, validity, uid, identity = data
        if (
            type(version) is not int
            or version != 2
            or not re.fullmatch("[a-f0-9]{24}", account_hash)
        ):
            raise ValueError
        validate_text(folder, "folder", 500, empty=False)
        # Naver returns 0 here. A header fingerprint also guards against UID reuse.
        integer(validity, "UIDVALIDITY", 0, 2**32 - 1)
        integer(uid, "UID", 1, 2**32 - 1)
        if not isinstance(identity, str) or not re.fullmatch(r"[a-f0-9]{64}", identity):
            raise ValueError
        return MessageReference(account_hash, folder, validity, uid, identity)
    except (ValueError, TypeError, MailError, RecursionError):
        raise MailError(
            "현재 계정의 검색 결과에서 받은 message_ref를 그대로 사용해 주세요.",
            code="invalid_reference",
        ) from None


def _body_bytes(data: dict, prefix: bytes) -> bytes:
    for key, value in data.items():
        if isinstance(key, bytes) and key.startswith(prefix) and isinstance(value, bytes):
            return value
    raise MailError("메일 본문 또는 헤더를 받지 못했습니다. 다시 검색해 주세요.")


def _received_at(data: dict) -> str | None:
    received = data.get(b"INTERNALDATE")
    return received.isoformat() if isinstance(received, datetime) else None


HEADER_FETCH = f"BODY.PEEK[{HEADER_SECTION}]<0.{MAX_HEADER_BYTES}>"


def _fingerprint(data):
    return hashlib.sha256(_body_bytes(data, b"BODY[HEADER.FIELDS")).digest()


def _collect(client, name, validity, criteria, charset, results, deadline):
    matches = sorted(client.search(criteria, charset=charset), reverse=True)
    uids = matches[: min(PER_FOLDER, results.remaining)]
    if len(uids) < len(matches):
        results.limited.append(name)
    # A zero UIDVALIDITY cannot protect against reuse between pages.
    fields = [HEADER_FETCH, "INTERNALDATE"] if not validity else ["INTERNALDATE"]
    items = []
    for start in range(0, len(uids), 100):
        if monotonic() >= deadline:
            raise TimeoutError
        batch = uids[start : start + 100]
        results.remaining -= len(batch)
        fetched = client.fetch(batch, fields)
        for uid in batch:
            data = fetched.get(uid)
            if not data:
                results.missing += 1
                continue
            fingerprint = None
            if not validity:
                fingerprint = _fingerprint(data)
            items.append(
                Candidate(data[b"INTERNALDATE"].timestamp(), name, uid, validity, fingerprint)
            )
    results.candidates.extend(items)
    results.searched.append(name)


def _header(account, item, data):
    raw = _body_bytes(data, b"BODY[HEADER.FIELDS")[:MAX_HEADER_BYTES]
    parsed = parse_mail(raw)
    flags = data.get(b"FLAGS")
    return {
        "folder": item.folder,
        "message_ref": _reference(
            account, item.folder, item.validity, item.uid, _mail_identity(parsed)
        ),
        **{key: parsed[key] for key in ("subject", "from", "to", "date_header")},
        "received_at": _received_at(data),
        "has_attachments": None,
        "unread": not any(flag.lower() == b"\\seen" for flag in flags)
        if flags is not None
        else None,
        "headers_may_be_truncated": parsed["headers_may_be_truncated"]
        or len(raw) >= MAX_HEADER_BYTES,
    }


class MailService:
    def __init__(
        self,
        credentials: Credentials | None = None,
        client_factory=None,
        *,
        credential_loader: Callable[[], Credentials] = load_credentials,
        exclusion_loader: Callable[[str], Exclusions | None] | None = None,
    ):
        self._cursors = CursorStore()
        self._credential_loader = credential_loader
        self._exclusion_loader = exclusion_loader
        self._credentials = credentials
        self._client_factory = client_factory or IMAPClient

    def _get_credentials(self) -> Credentials:
        return self._credentials or self._credential_loader()

    @contextmanager
    def session(self, credentials=None):
        credentials = credentials or self._get_credentials()
        client = None
        try:
            connect = imap_connector(self._client_factory)
            client = connect()
            client.normalise_times = False
            client.login(credentials.username, credentials.password)
            # IMAPClient 3.0.1's UTF-8 literal sender accesses this cache directly.
            # Naver does not populate it during login. Fetch it before any SEARCH.
            client.capabilities()
            yield client, credentials.username
        except MailError:
            raise
        except LoginError:
            raise MailError(
                "[auth_failed] 네이버 로그인에 실패했습니다. IMAP 사용 설정, 2단계 인증, "
                "선택한 출처의 앱 비밀번호를 확인해 주세요."
            ) from None
        except ssl.SSLError:
            raise MailError("TLS 인증서와 네트워크를 확인해 주세요.", code="tls_failed") from None
        except (OSError, TimeoutError):
            raise MailError(
                "네이버 IMAP 서버에 연결하지 못했습니다. 네트워크를 확인해 주세요.",
                code="connect_failed",
            ) from None
        except Exception:
            # Provider errors can contain usernames, queries or message data. Never echo them.
            raise MailError(
                "네이버 메일 요청을 처리하지 못했습니다. 메일함과 검색 조건을 확인해 주세요. "
                "한글 검색에서만 실패하면 날짜로 범위를 좁혀 검색한 뒤 본문을 확인해 주세요."
            ) from None
        finally:
            if client is not None:
                # LOGOUT only: no CLOSE (which can expunge) and no flag restoration writes.
                with suppress(Exception):
                    client.logout()

    @staticmethod
    def select(client, folder: str) -> dict:
        validate_text(folder, "folder", 500, empty=False)
        selected = client.select_folder(folder, readonly=True)  # IMAP EXAMINE
        if b"READ-WRITE" in selected:
            raise MailError(
                "읽기 전용 메일함 접근이 확인되지 않아 중단했습니다.", code="readonly_failed"
            )
        return selected

    def check_connection(self) -> dict:
        with self.session() as (client, _):
            try:
                selected = self.select(client, "INBOX")
            except Exception:
                raise MailError("받은메일함 읽기 전용 접근 실패", code="readonly_failed") from None
            return {"connected": True, "read_only": True, "inbox_count": selected.get(b"EXISTS")}

    def list_folders(self, exclusions: Exclusions | None = None) -> dict:
        with self.session() as (client, account):
            if self._exclusion_loader:
                exclusions = self._exclusion_loader(account)
            return folder_scope(client.list_folders(), exclusions).model_dump()

    def search(
        self,
        query: str = "",
        folder: str | None = None,
        sender: str = "",
        subject: str = "",
        since: str | None = None,
        before: str | None = None,
        unread_only: bool = False,
        limit: int = DEFAULT_PAGE,
        cursor: str | None = None,
        recipient: str = "",
        read_status: ReadStatus | None = None,
        *,
        deadline: float | None = None,
    ) -> dict:
        integer(limit, "limit", 1, MAX_PAGE)
        if folder is not None:
            validate_text(folder, "folder", empty=False)
        fields = (
            ("query", "TEXT", query),
            ("sender", "FROM", sender),
            ("recipient", "TO", recipient),
            ("subject", "SUBJECT", subject),
        )
        criteria: list = ["NOT", "DELETED"]
        charset = "US-ASCII"
        for name, key, value in fields:
            validate_text(value, name)
            if value:
                criteria += [key, value]
                if not value.isascii():
                    charset = "UTF-8"
        start, end = calendar_date(since), calendar_date(before)
        if start and end and start >= end:
            raise MailError("since는 before보다 이전 날짜여야 합니다.", code="invalid_input")
        if start:
            criteria += ["SINCE", start]
        if end:
            criteria += ["BEFORE", end]
        if type(unread_only) is not bool or read_status not in (None, "read", "unread"):
            raise MailError("읽음 조건을 확인하세요.", code="invalid_input")
        if read_status == "read":
            if unread_only:
                raise MailError("읽음과 미읽음을 동시에 지정할 수 없습니다.", code="invalid_input")
            criteria.append("SEEN")
        elif unread_only or read_status == "unread":
            criteria.append("UNSEEN")
        started = monotonic()
        if deadline is None:
            deadline = started + SEARCH_TIMEOUT
        credentials = self._get_credentials()
        binding = hashlib.sha256(
            repr((credentials.username, folder, criteria, limit)).encode()
        ).digest()
        results = self._cursors.resume(cursor, binding)
        with self.session(credentials) as (client, account):
            exclusions = (
                self._exclusion_loader(account)
                if folder is None and self._exclusion_loader
                else None
            )
            scope = resolve_scope(client, folder, exclusions)
            if results is None:
                results = Results(scope, binding, started + 300)
                self._scan(client, criteria, charset, results, deadline - 15)
            elif results.scope != scope:
                raise mismatch()
            page = results.candidates[results.offset : results.offset + limit]
            messages = self._headers(client, account, results, page, deadline)
        # Commit progress only after logout, while the caller is still waiting.
        if monotonic() >= deadline:
            raise MailError(
                "검색 시간이 초과되었습니다. 범위를 좁혀 다시 검색하세요.", code="search_timeout"
            )
        next_cursor = self._cursors.advance(cursor, results, limit)
        return results.page(folder, limit, messages, next_cursor)

    def _scan(self, client, criteria, charset, results, deadline):
        for name in results.scope.included:
            if monotonic() >= deadline:
                results.failed[name] = "timeout"
                continue
            if not results.remaining:
                results.limited.append(name)
                continue
            try:
                validity = int(self.select(client, name)[b"UIDVALIDITY"])
                _collect(client, name, validity, criteria, charset, results, deadline)
            except LoginError:
                raise
            except TimeoutError:
                results.failed[name] = "timeout"
            except Exception:
                results.failed[name] = "search_failed"
        if results.failed and not results.searched:
            raise MailError("모든 대상 메일함 검색에 실패했습니다. 범위를 확인하세요.")
        results.candidates.sort(key=lambda c: (-c.received, c.folder, -c.uid))

    def _headers(self, client, account, results, page, deadline):
        messages = {}
        for name in dict.fromkeys(item.folder for item in page):
            if monotonic() >= deadline:
                results.failed[name] = "timeout"
                continue
            group = [item for item in page if item.folder == name]
            try:
                validity = int(self.select(client, name)[b"UIDVALIDITY"])
                if validity != group[0].validity:
                    results.failed[name] = "stale_reference"
                    continue
                fetched = client.fetch(
                    [item.uid for item in group], [HEADER_FETCH, "FLAGS", "INTERNALDATE"]
                )
                for item in group:
                    data = fetched.get(item.uid)
                    if not data:
                        results.missing += 1
                        continue
                    if data[b"INTERNALDATE"].timestamp() != item.received or (
                        item.fingerprint and item.fingerprint != _fingerprint(data)
                    ):
                        results.failed[name] = "stale_reference"
                        continue
                    messages[item] = _header(account, item, data)
            except LoginError:
                raise
            except TimeoutError:
                results.failed[name] = "timeout"
            except Exception:
                results.failed[name] = "fetch_failed"
        return [messages[item] for item in page if item in messages]

    @contextmanager
    def _message(self, ref: MessageReference, fields: list[str]):
        folder, uid = ref.folder, ref.uid
        credentials = self._get_credentials()
        if ref.account_hash != hashlib.sha256(credentials.username.encode()).hexdigest()[:24]:
            raise MailError("현재 계정에서 다시 검색해 주세요.", code="account_mismatch")
        # Retain one credential snapshot so account changes cannot cross message references.
        with self.session(credentials) as (client, _):
            selected = self.select(client, folder)
            if selected.get(b"UIDVALIDITY") != ref.validity:
                raise MailError(
                    "메일함 식별 정보가 변경되었습니다. 다시 검색하세요.", code="stale_reference"
                )
            fetched = client.fetch([uid], fields)
            if uid not in fetched:
                raise MailError(
                    "메일이 이동되었거나 삭제되었습니다. 다시 검색해 주세요.",
                    code="message_missing",
                )
            yield client, fetched[uid]

    def _fetch_message(self, ref: MessageReference, fields: list[str]) -> dict:
        with self._message(ref, fields) as (_, data):
            return data

    @staticmethod
    def _check_identity(ref: MessageReference, parsed: dict) -> None:
        if _mail_identity(parsed) != ref.identity:
            raise MailError("메일 식별 정보가 다릅니다. 다시 검색하세요.", code="stale_reference")

    @contextmanager
    def _attachments(self, message_ref, attachment_ref):
        validate_selection(attachment_ref)
        ref = _decode_reference(message_ref)
        with self._message(ref, [HEADER_FETCH, "BODYSTRUCTURE"]) as (client, data):
            header = _body_bytes(data, b"BODY[HEADER.FIELDS")[:MAX_HEADER_BYTES]
            self._check_identity(ref, parse_mail(header))
            parts = list_parts(data.get(b"BODYSTRUCTURE"), message_ref, attachment_ref)
            yield client, ref.uid, parts

    def download_attachment(self, message_ref: str, attachment_ref: str, job: Download) -> dict:
        settings = download_settings()
        with self._attachments(message_ref, attachment_ref) as (client, uid, parts):
            (part,) = parts
            data = receive(client, uid, part, job, settings["max_mib"])
        return save_attachment(part, job, settings["folder"], data)

    def list_attachments(self, message_ref: str, attachment_ref: str | None = None) -> dict:
        with self._attachments(message_ref, attachment_ref) as (_, _, parts):
            files = [part.metadata for part in parts]
        return {
            "message_ref": message_ref,
            "attachments": files,
            "has_attachments": bool(files),
            "untrusted_content": True,
        }

    def read(self, message_ref: str, max_chars: int = DEFAULT_CHARS) -> dict:
        integer(max_chars, "max_chars", 1000, MAX_CHARS)
        ref = _decode_reference(message_ref)
        data = self._fetch_message(
            ref, [f"BODY.PEEK[]<0.{MAX_RAW_BYTES}>", "RFC822.SIZE", "INTERNALDATE"]
        )
        raw = _body_bytes(data, b"BODY[]")[:MAX_RAW_BYTES]
        raw_size = data.get(b"RFC822.SIZE")
        truncated = raw_size > len(raw) if isinstance(raw_size, int) else len(raw) >= MAX_RAW_BYTES
        parsed = parse_mail(raw, max_chars)
        self._check_identity(ref, parsed)
        return {
            "message_ref": message_ref,
            "folder": ref.folder,
            **parsed,
            "received_at": _received_at(data),
            "has_attachments": True if parsed["attachments"] else None,
            "max_chars": max_chars,
            "max_raw_bytes": MAX_RAW_BYTES,
            "raw_truncated": truncated,
            "body_truncated": truncated or parsed["body_truncated"],
            "untrusted_content": True,
        }
