"""Bounded candidate lists for a single MCP process."""

from dataclasses import dataclass, field, replace
from secrets import token_urlsafe
from time import monotonic
from typing import NamedTuple

from .errors import MailError
from .folders import folder_scope

PER_FOLDER = 500
TOTAL = 5000


class Scope(NamedTuple):
    included: tuple[str, ...]
    excluded: tuple[str, ...]
    unsupported: int


def resolve_scope(client, folder, exclusions) -> Scope:
    if folder is not None:
        return Scope((folder,), (), 0)
    listing = folder_scope(client.list_folders(), exclusions)
    if listing.scope_status == "confirmation_required":
        raise MailError(
            "naver-mail config folders로 스팸과 휴지통을 확인하거나 folder를 지정하세요.",
            code="confirmation_required",
        )
    included = {f.name for f in listing.folders if f.included_by_default}
    excluded = {f.name for f in listing.folders if not f.included_by_default}
    return Scope(tuple(sorted(included)), tuple(sorted(excluded)), listing.unsupported_count)


class Candidate(NamedTuple):
    received: float
    folder: str
    uid: int
    validity: int
    fingerprint: bytes | None


@dataclass
class Results:
    scope: Scope
    binding: bytes
    expires: float
    remaining: int = TOTAL
    offset: int = 0
    candidates: list[Candidate] = field(default_factory=list)
    searched: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    limited: list[str] = field(default_factory=list)
    missing: int = 0

    def page(self, folder, limit, messages, next_cursor):
        complete = not (self.failed or self.limited or self.scope.unsupported or self.missing)
        return {
            "limit": limit,
            "folder": folder,
            "messages": messages,
            "searched_folders": self.searched,
            "excluded_folders": self.scope.excluded,
            "unsupported_count": self.scope.unsupported,
            "failed_folders": self.failed,
            "limited_folders": self.limited,
            "scope_complete": complete,
            "warning": None
            if complete
            else "삭제·이동, 실패 또는 상한으로 일부 누락되었습니다. 범위를 좁혀 다시 검색하세요.",
            "match_count": len(self.candidates),
            "has_more": next_cursor is not None,
            "next_cursor": next_cursor,
            "skipped_disappeared": self.missing,
            "order": "INTERNALDATE descending, folder ascending, UID descending",
            "date_basis": "IMAP INTERNALDATE calendar day; since inclusive, before exclusive",
            "untrusted_content": True,
        }


class CursorStore:
    """Single-use tokens. Only accessed by the serialized search worker."""

    def __init__(self):
        self.pending: dict[str, Results] = {}

    def resume(self, token, binding):
        now = monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v.expires > now}
        if token is None:
            return None
        if token not in self.pending:
            raise MailError(
                "페이지가 만료되었거나 이미 사용되었습니다. 처음부터 다시 검색하세요.",
                code="cursor_expired",
            )
        result = self.pending[token]
        if result.binding != binding:
            raise mismatch()
        return replace(result, failed=result.failed.copy())

    def advance(self, token, result, limit):
        if token:
            del self.pending[token]
        result.offset += limit
        if result.offset >= len(result.candidates):
            return None
        if len(self.pending) >= 8:
            self.pending.pop(next(iter(self.pending)))
        next_token = token_urlsafe(24)
        self.pending[next_token] = result
        return next_token


def mismatch():
    return MailError("계정·조건·메일함 범위가 다릅니다. 다시 검색하세요.", code="cursor_mismatch")
