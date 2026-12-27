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
        if state == "damaged":
            self.structure = (
                b'(("MESSAGE" "EXTERNAL-BODY" NIL NIL NIL "7BIT" 110 NIL NIL)'
                b'("APPLICATION" "ZIP" NIL NIL NIL "BAD" 999 NIL '
                b'("ATTACHMENT" ("FILENAME" "=?bogus?B?/w==?="))) "MIXED" NIL NIL)'
            )
        if state == "bad_names":
            self.structure = (
                b'(("APPLICATION" "PDF" NIL NIL NIL "BASE64" 20 NIL '
                b'("ATTACHMENT" ("FILENAME" "=?bogus?B?7ZWc6riALnBkZg==?=")))'
                b"""("APPLICATION" "PDF" ("NAME*" "bogus''%ED%95%9C.pdf")"""
                b' NIL NIL "7BIT" 20 NIL NIL)'
                b"""("APPLICATION" "PDF" ("NAME*" "UTF-8''bad%XZ.pdf")"""
                b' NIL NIL "7BIT" 20 NIL NIL)'
                b"""("APPLICATION" "ZIP" ("NAME*0*" "UTF-8''A" "NAME*2*" "B.zip")"""
                b' NIL NIL "7BIT" 20 NIL NIL)'
                b' "MIXED" NIL NIL)'
            )
        if state == "multipart_file":
            self.structure = (
                b'((("TEXT" "PLAIN" NIL NIL NIL "7BIT" 20 1 NIL NIL)'
                b'("TEXT" "HTML" NIL NIL NIL "7BIT" 34 1 NIL NIL)'
                b' "ALTERNATIVE" NIL ("ATTACHMENT" ("FILENAME" "letter.mime")))'
                b' "MIXED" NIL NIL)'
            )
        if state == "broken":
            self.structure = b'("TEXT" "PLAIN")'
        if state == "attachments":
            self.raw = sample_mail()
            if "BODY.PEEK[]<0.1048576>" in fields:
                self.raw += b"https://example.invalid/large-file " + b"a" * 1100000
            self.structure = (
                # Only the MD5 extension is present. Disposition is omitted.
                b'((("TEXT" "PLAIN" NIL NIL NIL "7BIT" 1100035 1 NIL)'
                b'("IMAGE" "PNG" NIL "<cid>" NIL "BASE64" 200 NIL ("INLINE" NIL))'
                b' "RELATED" NIL NIL)'
                b'("APPLICATION" "PDF" NIL NIL NIL "BINARY" 3000000 NIL '
                b'("ATTACHMENT" ("FILENAME" "=?UTF-8?B?7ZWc6riALnBkZg==?=")))'
                b'("APPLICATION" "PDF" ("NAME*" "UTF-8\'\'%ED%95%9C%EA%B8%80.pdf") '
                b'NIL NIL "BASE64" 4000000 NIL ("ATTACHMENT" NIL)) "MIXED" NIL NIL)'
            )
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
        if state == "attachments":
            for row in rows.values():
                if b"BODY[]<0>" in row:
                    row[b"BODY[]<0>"] = self.raw[:1048576]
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
