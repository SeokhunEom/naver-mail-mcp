"""Opt-in real Keychain regression check using only a temporary, nonsecret item."""

import sys
import uuid

from keyring.backends.macOS import Keyring


def main():
    backend = Keyring()
    service = "local.codex.naver-mail.probe." + str(uuid.uuid4())
    created = False
    try:
        backend.set_password(service, "probe", "nonsecret-test-value")
        created = True
        assert backend.get_password(service, "probe") == "nonsecret-test-value"
        print("KEYCHAIN_ROUNDTRIP_OK")
        return 0
    except Exception as exc:
        print("KEYCHAIN_ROUNDTRIP_FAILED")
        while exc is not None:
            # Only error types and numeric status codes; never exception text.
            print(type(exc).__name__, [arg for arg in exc.args if type(arg) is int])
            exc = exc.__cause__
        return 1
    finally:
        if created:
            backend.delete_password(service, "probe")


if __name__ == "__main__":
    sys.exit(main())
