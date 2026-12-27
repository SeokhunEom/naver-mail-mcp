import re


class MailError(Exception):
    """A deliberately sanitized, user-facing error."""

    def __init__(self, message: str = "", *, code: str | None = None):
        # Existing CLI and credential adapters use a bracketed code in their text.
        legacy = re.match(r"^\[([a-z_]+)\] ", message)
        if legacy and code is None:
            code = legacy[1]
            message = message[legacy.end() :]
        self.code = code or "request_failed"
        self.message = message
        super().__init__(f"[{code}] {message}" if code else message)
