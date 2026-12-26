"""Read-only CLI diagnostics. Never include account or server data in reports."""

import json
import os
import ssl
import sys
from collections.abc import Iterator
from contextlib import redirect_stderr, redirect_stdout, suppress
from dataclasses import asdict, dataclass
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic

from .errors import MailError

TOTAL_SECONDS = 30
STAGES = {
    "installation": "설치",
    "config": "일반 설정",
    "credentials": "자격증명 접근",
    "tls": "TLS 연결",
    "auth": "인증",
    "read_only": "읽기 전용 접근",
}
NOTICE = "AI 연결 대상의 등록과 실제 연결은 해당 앱에서 따로 확인하세요."


@dataclass(frozen=True)
class Step:
    stage: str
    status: str
    message: str
    code: str | None = None


def check(installed: str | None, use_env: bool, offline: bool) -> Iterator[Step]:
    from imapclient import IMAPClient, SocketTimeout
    from mcp.server.fastmcp import FastMCP  # noqa: F401

    from .credentials import active_settings, credentials_for, environment_credentials
    from .mail import MailService

    if not installed:
        raise MailError("[install_failed] naver-mail-mcp를 다시 설치하세요.")
    yield Step("installation", "ok", "설치 확인")
    if use_env:
        yield Step("config", "skipped", "--env는 일반 설정을 사용하지 않습니다.")
        credentials = environment_credentials()
    else:
        profile = active_settings()
        if profile is None:
            yield Step("config", "skipped", "설정 없음. 기존 macOS 키체인을 확인합니다.")
        else:
            yield Step("config", "ok", "설정 확인")
        credentials = credentials_for(profile)
    yield Step("credentials", "ok", "자격증명 접근 확인")
    if offline:
        for stage in ("tls", "auth", "read_only"):
            yield Step(stage, "skipped", "오프라인 진단")
        return

    context = ssl.create_default_context()
    for attempt in range(2):
        try:
            client = IMAPClient(
                "imap.naver.com",
                port=993,
                ssl=True,
                use_uid=True,
                ssl_context=context,
                # IMAPClient 3.0.1 accepts SocketTimeout despite its float annotation.
                timeout=SocketTimeout(connect=5, read=10),  # ty: ignore[invalid-argument-type]
            )
            break
        except (TimeoutError, ConnectionResetError):
            if attempt:
                raise
    try:
        yield Step("tls", "ok", "인증서 검증과 연결 확인")
        client.login(credentials.username, credentials.password)
        yield Step("auth", "ok", "로그인 확인")
        MailService.select(client, "INBOX")
    finally:
        with suppress(Exception):
            client.logout()
    yield Step("read_only", "ok", "받은메일함 읽기 전용 선택 확인")


def failure(stage: str, exc: Exception) -> Step:
    code, message = "diagnosis_failed", "설치와 설정을 확인한 뒤 다시 실행하세요."
    if stage == "installation":
        code, message = "install_failed", "naver-mail-mcp를 다시 설치하세요."
    elif isinstance(exc, TimeoutError):
        code = "connect_timeout" if stage == "tls" else "read_timeout"
        message = "네트워크 상태를 확인하고 잠시 후 다시 실행하세요."
    elif stage == "tls":
        if isinstance(exc, ssl.SSLError):
            code, message = "tls_failed", "시스템 시각과 TLS 인증서를 확인하세요."
        else:
            code, message = "connect_failed", "네트워크와 IMAP 993 포트 접근을 확인하세요."
    elif stage == "auth":
        code, message = "auth_failed", "IMAP 사용 설정과 2단계 인증, 앱 비밀번호를 확인하세요."
    elif stage == "read_only":
        code, message = "read_only_failed", "네이버 메일에서 받은메일함 접근을 확인하세요."
    elif isinstance(exc, MailError):
        # Only local settings and credential adapters emit sanitized MailError.
        tag, _, message = str(exc).partition("] ")
        code = tag.removeprefix("[")

    return Step(stage, "failed", message, code)


def collect(installed: str | None, use_env: bool, offline: bool) -> list[Step]:
    # Socket timeouts alone do not cover DNS, OS prompts or a slow stream of bytes.
    results: SimpleQueue[Step] = SimpleQueue()

    def worker():
        checks = check(installed, use_env, offline)
        for stage in STAGES:
            try:
                results.put(next(checks))
            except Exception as exc:
                results.put(failure(stage, exc))
                return

    steps = []
    deadline = monotonic() + TOTAL_SECONDS
    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        Thread(target=worker, daemon=True).start()
        for stage in STAGES:
            try:
                step = results.get(timeout=max(0, deadline - monotonic()))
            except Empty:
                step = Step(
                    stage,
                    "failed",
                    "저장소 승인과 네트워크를 확인하고 다시 실행하세요.",
                    "diagnosis_timeout",
                )
            steps.append(step)
            if step.status == "failed":
                steps.extend(
                    Step(name, "skipped", "이전 단계 실패") for name in list(STAGES)[len(steps) :]
                )
                break
    return steps


def diagnose(installed: str | None, use_env: bool, offline: bool, machine: bool) -> bool:
    steps = collect(installed, use_env, offline)
    ok = all(step.status != "failed" for step in steps)
    if machine:
        print(
            json.dumps(dict(ok=ok, offline=offline, steps=list(map(asdict, steps)), notice=NOTICE))
        )
    else:
        labels = {"ok": "성공", "failed": "실패", "skipped": "생략"}
        lines = []
        for step in steps:
            code = f" [{step.code}]" if step.code else ""
            lines.append(f"{STAGES[step.stage]} - {labels[step.status]}{code} {step.message}")
        output = "\n".join([*lines, NOTICE])
        try:
            print(output)
        except UnicodeEncodeError:
            sys.stdout.buffer.write((output + "\n").encode("utf-8"))
    return ok
