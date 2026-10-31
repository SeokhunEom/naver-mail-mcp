"""MCP integration fixture. This is never referenced by production configuration."""

from naver_mail import server
from naver_mail.credentials import Credentials
from naver_mail.mail import MailService
from tests.fakes import FakeIMAP

server.service = MailService(Credentials("reader@naver.com", "fake"), FakeIMAP().factory)
server.mcp.run(transport="stdio")
