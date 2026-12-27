"""Account setup shared by terminal and future local clients."""

from uuid import uuid4

from .credentials import ACCOUNT, Credentials, discard_entry, read_entry, save_credentials
from .errors import MailError
from .mail import MailService
from .settings import Settings, activate, read_settings


def configure(credentials: Credentials | None) -> Settings:
    """None explicitly requests migration of the personal macOS entry."""
    stage = "일반 설정 확인"
    candidate = None
    try:
        previous = read_settings()
        if credentials is None:
            stage = "기존 키체인 조회"
            credentials = read_entry(ACCOUNT)
        stage = "IMAP 연결 확인"
        MailService(credentials).check_connection()
        stage = "보안 저장소 저장"
        candidate = Settings(credentials.username, uuid4().hex)
        save_credentials(credentials, candidate.entry)
        stage = "보안 저장소 재조회"
        if read_entry(candidate.entry) != credentials:
            raise MailError("[store_mismatch] 저장한 값이 일치하지 않습니다.")
        stage = "일반 설정 교체"
        if read_settings() != previous:
            raise MailError("[config_changed] 다른 설정 작업이 완료되었습니다.")
        activate(candidate)
    except (Exception, KeyboardInterrupt) as exc:
        # An interrupt can arrive after rename but before it returns to Python.
        if candidate is not None:
            try:
                committed = read_settings() == candidate
            except MailError:
                raise MailError(
                    f"{stage} 중 설정 상태를 확인하지 못했습니다. naver-mail config로 확인하세요."
                ) from None
            if committed:
                return _finish(previous, candidate)
            try:
                discard_entry(candidate.entry)
            except MailError:
                stage += " (새 보안 저장소 항목이 남아 있을 수 있습니다)"
        detail = str(exc) if isinstance(exc, MailError) else "작업이 중단되었습니다."
        raise MailError(
            f"{stage} 실패. {detail} 이 작업은 일반 설정을 교체하지 않았습니다."
        ) from None

    return _finish(previous, candidate)


def _finish(previous: Settings | None, candidate: Settings) -> Settings:
    if previous is not None:
        try:
            discard_entry(previous.entry)
        except (MailError, KeyboardInterrupt):
            raise MailError(
                "[cleanup_failed] 새 설정이 적용되었습니다. 이전 항목 삭제를 확인하지 못했습니다."
            ) from None
    return candidate


def configure_folders(junk: str | None, trash: str | None, reset: bool, use_env: bool) -> dict:
    from dataclasses import replace

    from .credentials import active_settings, credentials_for, environment_credentials
    from .settings import Exclusions

    changing = junk is not None or trash is not None
    if (reset and changing) or (use_env and (reset or changing)):
        raise MailError(
            "[invalid_exclusions] --env 또는 --reset과 제외 지정을 함께 쓸 수 없습니다."
        )
    if use_env:
        return MailService(environment_credentials()).list_folders()

    current = active_settings()
    credentials = credentials_for(current)
    if not changing and not reset:
        return MailService(credentials).list_folders()
    if current is None:
        raise MailError("[config_missing] naver-mail setup --migrate 후 다시 시도하세요.")
    exclusions = None
    if changing:
        try:
            if junk is None or trash is None:
                raise ValueError
            exclusions = Exclusions(junk, trash)
        except ValueError:
            raise MailError(
                "[invalid_exclusions] INBOX 이외의 서로 다른 --junk와 --trash를 지정하세요."
            ) from None
    result = MailService(replace(credentials, exclusions=exclusions)).list_folders()
    if changing and result["scope_status"] != "user":
        raise MailError("[invalid_exclusions] 목록에서 선택 가능한 정확한 이름을 확인하세요.")
    if read_settings() != current:
        raise MailError("[config_changed] 다른 설정 작업이 완료되었습니다.")
    activate(replace(current, version=2 if changing else 1, exclusions=exclusions))
    return result
