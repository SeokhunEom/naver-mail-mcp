"""Bounded MIME part transfer and local publication."""

import base64
import os
import quopri
import re
import secrets
import stat
import sys
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from threading import Event
from time import monotonic

from .attachments import Part
from .errors import MailError

DOWNLOAD_TIMEOUT = 120
MIB = 1024 * 1024
WIRE_LIMIT = 36 * MIB


@dataclass
class Download:
    deadline: float = field(default_factory=lambda: monotonic() + DOWNLOAD_TIMEOUT)
    cancelled: Event = field(default_factory=Event)

    pending: str | None = None

    def timeout_message(self):
        message = "다운로드 시간이 초과되었습니다."
        if self.pending:
            message += f" 정리가 지연될 수 있습니다. 다운로드 폴더에서 {self.pending}을 확인하세요."
        return message

    def check(self):
        if self.cancelled.is_set() or monotonic() >= self.deadline:
            raise MailError(self.timeout_message(), code="download_timeout")


def _chunks(client, uid, part: Part, job: Download):
    offset = 0
    suffix = b""
    while True:
        job.check()
        count = min(MIB, WIRE_LIMIT - offset)
        if not count:
            raise too_large()
        request = f"BODY.PEEK[{part.section}]<{offset}.{count}>"
        rows = client.fetch([uid], [request])
        chunk = rows.get(uid, {}).get(f"BODY[{part.section}]<{offset}>".encode())
        if not isinstance(chunk, bytes) or len(chunk) > count:
            raise MailError("첨부파일 부분 조회에 실패했습니다.", code="download_incomplete")
        # Naver may exclude the final CRLF from a base64 part's BODYSTRUCTURE
        # octet count. Keep two bytes across fetch boundaries, including empty EOF.
        suffix = (suffix + chunk[-2:])[-2:]
        offset += len(chunk)
        yield chunk
        if len(chunk) < count:
            if part.wire_size is None or offset == part.wire_size:
                return
            if part.encoding != b"base64" or offset != part.wire_size + 2 or suffix != b"\r\n":
                raise MailError("첨부파일 전송 크기가 다릅니다.", code="download_incomplete")
            return


def too_large():
    return MailError("다운로드 크기 제한을 초과했습니다.", code="attachment_too_large")


def _decoded(chunks, encoding):
    if encoding in (b"binary", b"7bit", b"8bit"):
        yield from chunks
        return
    tail = b""
    try:
        if encoding == b"base64":
            for chunk in chunks:
                block = tail + chunk.translate(None, b" \t\r\n")
                # Keep the final quartet until EOF. Padding anywhere else is invalid.
                split = max(0, (len(block) - 1) // 4 * 4)
                if b"=" in block[:split]:
                    raise ValueError
                yield base64.b64decode(block[:split], validate=True)
                tail = block[split:]
            yield base64.b64decode(tail, validate=True)
            return
        if encoding == b"quoted-printable":
            for chunk in chunks:
                block = tail + chunk
                pos = block.rfind(b"=", max(0, len(block) - 2))
                tail = b""
                if pos >= 0:
                    block, tail = block[:pos], block[pos:]
                if re.search(rb"=(?![\da-fA-F]{2}|\r?\n)", block):
                    raise ValueError
                yield quopri.decodestring(block)
            if tail not in (b"", b"=\n"):
                raise ValueError
            return
    except ValueError:
        pass
    raise MailError("첨부파일 전달 인코딩을 확인하세요.", code="decode_failed")


def receive(client, uid, part: Part, job: Download, max_mib: int) -> BytesIO:
    limit = max_mib * MIB
    if (part.wire_size or 0) >= WIRE_LIMIT or (part.metadata["size_bytes"] or 0) > limit:
        raise too_large()
    data = BytesIO()
    for block in _decoded(_chunks(client, uid, part, job), part.encoding):
        job.check()
        if data.tell() + len(block) > limit:
            raise too_large()
        data.write(block)
    return data


def _filename(name):
    if (
        not name
        or len(name.encode()) > 180
        or name.endswith((" ", "."))
        or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name)
        or re.fullmatch(
            r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
            name.split(".")[0].rstrip(),
            re.I,
        )
    ):
        return "attachment.bin"
    return name


@contextmanager
def _directory(path: Path):
    """Anchor POSIX operations to the directory and pin Windows ancestors against rename."""
    with ExitStack() as stack:
        if os.name == "nt":
            import win32con
            import win32file

            # pywin32 312 omits FILE_FLAG_OPEN_REPARSE_POINT from win32con.
            open_reparse_point = 0x00200000
            if not re.fullmatch("[a-zA-Z]:", path.drive):
                raise OSError
            current = Path(path.anchor)
            for component in path.parts[1:]:
                if component.endswith((" ", ".")) or ":" in component:
                    raise OSError
                current /= component
                if current == path:
                    current.mkdir(exist_ok=True)
                try:
                    handle = win32file.CreateFile(
                        str(current),
                        0,
                        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
                        None,
                        win32con.OPEN_EXISTING,
                        win32con.FILE_FLAG_BACKUP_SEMANTICS | open_reparse_point,
                        None,
                    )
                except Exception:
                    raise OSError from None
                stack.callback(handle.Close)
                info = current.lstat()
                if (
                    not stat.S_ISDIR(info.st_mode)
                    or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    raise OSError
            yield None
        else:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = os.open(path.anchor, flags)
            stack.callback(os.close, fd)
            for index, component in enumerate(path.parts[1:], 1):
                if index == len(path.parts) - 1:
                    try:
                        os.mkdir(component, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                fd = os.open(component, flags, dir_fd=fd)
                stack.callback(os.close, fd)
            yield fd


def _publish(directory, fd, name, job, data):
    temp = f".naver-{secrets.token_hex(16)}.part"
    source = directory / temp if fd is None else Path(temp)
    handle = os.open(
        source, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600, dir_fd=fd
    )
    job.pending = temp
    published = None
    identity = None
    moved = False
    try:
        with os.fdopen(handle, "wb") as stream:
            identity = os.fstat(stream.fileno())
            stream.write(data.getbuffer())
            stream.flush()
            os.fsync(stream.fileno())
        for number in range(1000):
            suffix = Path(name).suffix
            candidate = name if not number else f"{name.removesuffix(suffix)} ({number}){suffix}"
            if not os.path.samestat(identity, os.stat(source, dir_fd=fd, follow_symlinks=False)):
                raise OSError
            job.check()
            try:
                if fd is None:
                    # Windows rename never replaces a destination.
                    os.rename(source, directory / candidate)
                    moved = True
                else:
                    os.link(source, candidate, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                published = candidate
                return directory / candidate
            except FileExistsError:
                continue
        raise OSError
    finally:
        if not moved:
            try:
                if identity is None or not os.path.samestat(
                    identity, os.stat(source, dir_fd=fd, follow_symlinks=False)
                ):
                    raise OSError
                os.unlink(source, dir_fd=fd)
            except OSError:
                # A cancelled MCP request no longer has a response channel.
                # Only the random temporary name is safe to put on stderr.
                if job.cancelled.is_set():
                    print(f"[cleanup_failed] Check download folder for {temp}", file=sys.stderr)
                message = f"임시 파일 {temp} 정리에 실패했습니다. 다운로드 폴더를 확인하세요."
                if published:
                    message += f" 완료 파일 {published}도 생성되었습니다."
                raise MailError(message, code="cleanup_failed") from None
        job.pending = None


def save_attachment(part: Part, job: Download, folder: str, data: BytesIO):
    job.check()
    directory = Path(folder)
    name = part.metadata["name"]
    try:
        with _directory(directory) as fd:
            path = _publish(directory, fd, _filename(name), job, data)
    except (OSError, NotImplementedError):
        raise MailError(
            "다운로드 폴더의 링크, 권한과 남은 공간을 확인하세요.", code="save_failed"
        ) from None
    return {
        "path": str(path),
        "original_name": name,
        "saved_name": path.name,
        "size_bytes": data.tell(),
        "content_type": part.metadata["content_type"],
        "untrusted_content": True,
    }
