"""Wire models for mailbox search and reading. Keep the original flat MCP arguments."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .settings import MAX_MIB

MAX_REFERENCE = 4096
DEFAULT_PAGE = 20
MAX_PAGE = 100
DEFAULT_CHARS = 20000
MAX_CHARS = 40000
MAX_RAW_BYTES = 1024 * 1024
ReadStatus = Literal["read", "unread"]
Text = Annotated[str, Field(max_length=500, pattern=r"^[^\x00-\x1f\x7f]*$")]
Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class Arguments(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Search(Arguments):
    query: Text = ""
    folder: Annotated[Text, Field(min_length=1)] | None = None
    sender: Text = ""
    recipient: Text = ""
    subject: Text = ""
    since: Day | None = None
    before: Day | None = None
    unread_only: bool = False
    read_status: ReadStatus | None = None
    limit: int = Field(default=DEFAULT_PAGE, ge=1, le=MAX_PAGE)
    cursor: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{32}$")


class MessageRequest(Arguments):
    message_ref: str = Field(min_length=1, max_length=MAX_REFERENCE)


class Read(MessageRequest):
    max_chars: int = Field(default=DEFAULT_CHARS, ge=1000, le=MAX_CHARS)


class Evidence(BaseModel):
    message_ref: str
    subject: str
    sender: str = Field(alias="from")
    to: str
    date_header: str
    received_at: str | None
    has_attachments: bool | None
    headers_may_be_truncated: bool


class Header(Evidence):
    folder: str
    unread: bool | None


class SearchPage(BaseModel):
    folder: str | None
    searched_folders: list[str]
    excluded_folders: list[str]
    unsupported_count: int
    failed_folders: dict[str, str]
    limited_folders: list[str]
    scope_complete: bool
    warning: str | None
    limit: int = Field(ge=1, le=MAX_PAGE)
    messages: list[Header]
    match_count: int
    has_more: bool
    next_cursor: str | None
    skipped_disappeared: int
    order: str
    date_basis: str
    untrusted_content: Literal[True]


class Attachment(BaseModel):
    name: str
    content_type: str


class ListAttachments(MessageRequest):
    attachment_ref: str | None = Field(default=None, max_length=64)


class DownloadAttachment(MessageRequest):
    attachment_ref: str = Field(pattern=r"^[a-f0-9]{64}$")


class SavedAttachment(BaseModel):
    path: str
    original_name: str | None
    saved_name: str
    size_bytes: int = Field(ge=0, le=MAX_MIB * 1024 * 1024)
    content_type: str
    untrusted_content: Literal[True]


class ListedAttachment(BaseModel):
    attachment_ref: str
    name: str | None
    content_type: str
    size_bytes: int | None
    inline_image: bool
    decoding_warning: bool


class AttachmentList(BaseModel):
    message_ref: str
    attachments: list[ListedAttachment]
    has_attachments: bool
    untrusted_content: Literal[True]


class Message(Evidence):
    folder: str
    message_id: str
    body: str = Field(max_length=MAX_CHARS)
    max_chars: int = Field(ge=1000, le=MAX_CHARS)
    max_raw_bytes: int
    body_available: bool
    raw_truncated: bool
    body_truncated: bool
    decoding_warning: bool
    attachments: list[Attachment]
    attachments_read: Literal[False]
    untrusted_content: Literal[True]


class Failure(BaseModel):
    code: str
    message: str


FolderRole = Literal["junk", "trash", "sent", "archive"]


class Folder(BaseModel):
    name: Text = Field(min_length=1)
    role: FolderRole | None
    included_by_default: bool | None


class FolderScope(BaseModel):
    folders: list[Folder]
    unsupported_count: int
    scope_status: Literal["server", "user", "confirmation_required"]
    search_default: Literal["all"] = "all"
    untrusted_content: Literal[True] = True
