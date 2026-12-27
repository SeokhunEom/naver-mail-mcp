"""Turn IMAPClient BODYSTRUCTURE data into selectable MIME leaves."""

import hashlib
import re
from dataclasses import dataclass
from email.errors import CharsetError, UndecodableBytesDefect
from email.message import EmailMessage
from email.utils import quote

from .errors import MailError


def _token(value: bytes) -> str:
    if not isinstance(value, bytes) or not re.fullmatch(rb"[a-zA-Z0-9!#$%&'*+.^_`{|}~-]+", value):
        raise ValueError
    return value.decode("ascii").lower()


def _name(params, key):
    if params is None:
        return None
    if not isinstance(params, tuple) or len(params) % 2:
        raise ValueError
    fields = []
    for label, value in zip(params[::2], params[1::2], strict=True):
        label = _token(label)
        if label == key or label.startswith(key + "*"):
            text = value.decode("utf-8", "replace")
            if "\r" in text or "\n" in text:
                return None, True
            if label.endswith("*"):
                if re.search(r"%(?![a-fA-F0-9]{2})", text) or not re.fullmatch(
                    r"[a-zA-Z0-9!#$%&'+.^_`|~-]+", text
                ):
                    return None, True
                fields.append(f"{label}={text}")
            else:
                fields.append(f'{label}="{quote(text)}"')
    if not fields:
        return None
    message = EmailMessage()
    header = "Content-Disposition" if key == "filename" else "Content-Type"
    prefix = "attachment" if key == "filename" else "application/octet-stream"
    message[header] = "; ".join([prefix, *fields])
    # RFC 2047 encoded words inside quoted filenames are common. Permit that
    # syntax, but never accept a charset fallback or a broken RFC 2231 series.
    extended = any(field.startswith(key + "*") for field in fields)
    for defect in message[header].defects:
        if extended or isinstance(defect, (CharsetError, UndecodableBytesDefect)):
            return None, True
    name = message.get_filename()
    if not name or "\ufffd" in name or "=?" in name or any(ord(c) < 32 for c in name):
        return None, True
    return name, False


def _file_info(node, major, minor, offset, type_params):
    disposition = node[offset + 1] if len(node) > offset + 1 else None
    kind, params = "", None
    if disposition is not None:
        kind, params = disposition
        kind = _token(kind)
    filename = _name(params, "filename") or _name(type_params, "name")
    if major in ("text", "multipart") and not filename and kind != "attachment":
        return None
    name, warning = filename or (None, False)
    return {
        "name": name,
        "decoding_warning": warning,
        "content_type": f"{major}/{minor}",
        "inline_image": major == "image"
        and kind != "attachment"
        and (kind == "inline" or bool(node[3])),
        "size_bytes": None,
    }


def _parts(node, path=()):
    if not isinstance(node, tuple) or len(node) < 2:
        raise ValueError
    if isinstance(node[0], list):
        if not node[0]:
            raise ValueError
        info = _file_info(node, "multipart", _token(node[1]), 2, node[2] if len(node) > 2 else None)
        if info:
            if not path:  # Section 1 would select the first child of a multipart root.
                raise ValueError
            yield path, node, info
            return
        for index, child in enumerate(node[0], 1):
            yield from _parts(child, (*path, index))
        return

    major, minor = map(_token, node[:2])
    mime = f"{major}/{minor}"
    # First extension field after the basic, text or encapsulated-message fields.
    offset = 8 if major == "text" else 10 if mime == "message/rfc822" else 7
    if len(node) < offset or major == "multipart":
        raise ValueError
    if major == "text" and type(node[7]) is not int:
        raise ValueError
    if mime == "message/rfc822" and not isinstance(node[8], tuple):
        raise ValueError
    if mime == "message/external-body":
        return
    info = _file_info(node, major, minor, offset, node[2])
    if info is None:
        return
    encoding = node[5].lower() if isinstance(node[5], bytes) else None
    if encoding in (b"7bit", b"8bit", b"binary"):
        if type(node[6]) is int and node[6] >= 0:
            info["size_bytes"] = node[6]
    elif encoding not in (b"base64", b"quoted-printable"):
        info["decoding_warning"] = True
    yield path or (1,), node, info


def validate_selection(selection: str | None) -> None:
    if selection is not None and not re.fullmatch(r"[a-f0-9]{64}", selection):
        raise invalid_selection()


def invalid_selection() -> MailError:
    return MailError(
        "해당 메시지의 첨부 목록에서 다시 선택하세요.", code="invalid_attachment_reference"
    )


@dataclass(frozen=True)
class Part:
    metadata: dict
    section: str
    encoding: bytes
    wire_size: int | None


def list_parts(structure, message_ref: str, selection: str | None) -> list[Part]:
    files = []
    try:
        for section, node, metadata in _parts(structure):
            digest = hashlib.sha256(repr((message_ref, section, tuple(node))).encode()).hexdigest()
            if selection is None or selection == digest:
                multipart = isinstance(node[0], list)
                encoding = b"binary" if multipart else node[5]
                size = None if multipart else node[6]
                files.append(
                    Part(
                        {"attachment_ref": digest, **metadata},
                        ".".join(map(str, section)),
                        encoding.lower() if isinstance(encoding, bytes) else b"",
                        size if type(size) is int and size >= 0 else None,
                    )
                )
    except (ValueError, TypeError, AttributeError, RecursionError):
        raise MailError("첨부파일 구조를 확인할 수 없습니다.", code="invalid_structure") from None
    if selection is not None and not files:
        raise invalid_selection()
    return files
