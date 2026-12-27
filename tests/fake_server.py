"""MCP integration fixture. This is never referenced by production configuration."""

import asyncio
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from naver_mail import pagination, server
from naver_mail.credentials import Credentials
from naver_mail.mail import MailService
from tests.fakes import FakeIMAP, sample_mail


def scenario():
    return Path(sys.argv[1]).read_text() if len(sys.argv) > 1 else ""


class ChangingMailbox(FakeIMAP):
    def logout(self):
        super().logout()
        server.SEARCH_TIMEOUT = 0.3 if scenario() == "short_next" else 60

    def list_folders(self):
        folders = super().list_folders()
        if scenario() == "ambiguous":
            return folders[:-1]
        if scenario() == "renamed":
            return folders + [((), b"/", "new")]
        if scenario() == "budget":
            return folders + [((), b"/", f"box{n}") for n in range(10)]
        return folders

    def select_folder(self, folder, readonly=False):
        self.folder = folder
        self.validity = 0
        return super().select_folder(folder, readonly)

    def search(self, criteria, charset):
        if scenario() == "timeout" and self.folder == "INBOX":
            raise TimeoutError
        if self.folder == "보관함":
            raise RuntimeError("sensitive provider data")
        if scenario() == "budget":
            return list(range(1, 501))
        if scenario() == "large":
            return list(range(1, 502))
        if scenario() == "changed":
            return [11, 13, 14]
        return [11, 12, 13]

    def fetch(self, uids, fields):
        state = scenario()
        if state == "slow":
            time.sleep(0.6)
        self.disappeared = set()
        if state == "changed":
            self.disappeared = {12}
        if state == "reused":
            self.raw = sample_mail("replacement")
        if state == "budget" and self.folder == "INBOX" and 1 in uids:
            raise RuntimeError("last batch failed")
        rows = super().fetch(uids, fields)
        if self.folder == "보낸메일함" and 11 in rows:
            rows[11][b"INTERNALDATE"] = datetime(2026, 11, 1, tzinfo=UTC)
        if state == "replacement" and 12 in rows:
            rows[12][b"INTERNALDATE"] = datetime(2026, 11, 15, tzinfo=UTC)
        return rows


def credentials():
    return Credentials("other@naver.com" if scenario() == "account" else "reader@naver.com", "fake")


if len(sys.argv) > 1:
    pagination.monotonic = lambda: time.monotonic() + (301 if scenario() == "expired" else 0)

client = ChangingMailbox() if len(sys.argv) > 1 else FakeIMAP()
server.service = MailService(credential_loader=credentials, client_factory=client.factory)
asyncio.run(server.serve_stdio())
