"""Installed command-line interface for the local MCP server."""

import argparse
import getpass
import json
import sys
import warnings
from importlib.metadata import PackageNotFoundError, version

from . import settings as profile
from .errors import MailError
from .guides import GUIDES, connection_guide
from .settings import normalize_username, read_settings


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally repeats unrecognized arguments, including pasted secrets.
        self.exit(2, "Invalid arguments. See naver-mail --help.\n")


def print_result(message: str) -> None:
    try:
        print(message)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((message + "\n").encode("utf-8"))


def show_config() -> None:
    settings = read_settings()
    if settings is None:
        if not profile.supports_migration():
            print("일반 설정 없음. naver-mail setup을 실행하세요.")
            return
        print("일반 설정 없음. 기존 macOS 키체인 default 사용 여부는 확인하지 않았습니다.")
        print("신규 설정은 naver-mail setup, 기존 연결 이관은 naver-mail setup --migrate")
        return
    print(f"설정 버전 {settings.version} / {settings.source} / {settings.username}")


def setup(migrate: bool) -> None:
    from .credentials import make_credentials
    from .setup import configure

    if migrate and not profile.supports_migration():
        raise MailError("--migrate는 기존 macOS 연결 전용입니다.")
    read_settings()  # Reject incompatible versions before collecting a password.
    print("네이버 IMAP 사용과 2단계 인증을 설정하고 앱 비밀번호를 준비해 주세요.")
    print("검증 후 현재 메일 계정 설정을 교체합니다.")
    if not sys.stdin.isatty():
        raise MailError("[hidden_input_failed] 설정은 직접 연 로컬 터미널에서 실행해 주세요.")
    credentials = None
    if not migrate:
        try:
            username = normalize_username(input("네이버 ID 또는 이메일: "))
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("네이버 앱 비밀번호 (숨김 입력): ")
        except (EOFError, KeyboardInterrupt, getpass.GetPassWarning, OSError, UnicodeError):
            raise MailError(
                "[hidden_input_failed] 숨김 입력 중단. 로컬 터미널에서 다시 실행하세요."
            ) from None
        credentials = make_credentials(username, password)
    settings = configure(credentials)
    print("전체 검색 범위와 제외 대상 확인: naver-mail config folders")
    print(f"설정 완료. {settings.username} 읽기 전용 접근과 보안 저장소 재조회를 확인했습니다.")


def main() -> None:
    description = "네이버 메일 읽기 전용 MCP"
    serve_help = "표준 입출력(stdio)으로 MCP 서버 실행"
    setup_help = "메일 계정 설정"
    config_help = "일반 설정 조회 및 AI 연결 대상 등록 안내 출력"
    env_help = "이 실행에서만 환경변수 사용 (저장하지 않음)"
    env_success = (
        "읽기 전용 접근 확인 완료. 환경변수 값과 출처 선택은 저장하지 않았습니다.\n"
        "GUI 앱도 serve --env 실행 시 두 환경변수를 전달해야 합니다."
    )
    doctor_help = "메일 연결 단계별 진단"
    offline_help = "네이버 접속 없이 로컬 검사만 실행"
    json_help = "진단 결과를 JSON으로 출력"
    clear_env_help = "환경변수 제거 방법만 안내 (저장소 변경 없음)"
    clear_help = "현재 설정의 자격증명만 삭제"
    migrate_help = "기존 macOS 키체인 default 항목 이관"
    try:
        (description + serve_help + env_success).encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:
        description = "Read-only Naver Mail MCP"
        serve_help = "Run the MCP server over stdio"
        setup_help = "Configure one mail account"
        config_help = "Show settings or print MCP registration instructions"
        env_help = "Use environment credentials for this invocation only"
        env_success = (
            "Read-only access verified. Nothing was saved.\n"
            "GUI apps must pass both variables to serve --env."
        )
        doctor_help = "Check mail connection"
        offline_help = "Skip network checks"
        json_help = "Print JSON"
        clear_env_help = "Only explain how to remove environment variables"
        clear_help = "Clear the configured credential"
        migrate_help = "Import the legacy macOS Keychain entry"

    parser = Parser(prog="naver-mail", description=description)
    try:
        installed = version("naver-mail-mcp")
    except PackageNotFoundError:
        installed = None
    parser.add_argument("--version", action="version", version=f"%(prog)s {installed or 'unknown'}")
    commands = parser.add_subparsers(dest="command")
    credentials = commands.add_parser("credentials", help=clear_help)
    actions = credentials.add_subparsers(dest="action", required=True)
    clear = actions.add_parser("clear", description=clear_help, allow_abbrev=False)
    target = clear.add_mutually_exclusive_group()
    target.add_argument("--env", action="store_true", help=clear_env_help)
    target.add_argument("--legacy", action="store_true", help="macOS Keychain default")
    server = commands.add_parser("serve", help=serve_help, allow_abbrev=False)
    server.add_argument("--env", action="store_true", help=env_help)
    config = commands.add_parser("config", help=config_help)
    actions = config.add_subparsers(dest="action")
    actions.add_parser("backup", allow_abbrev=False)
    downloads = actions.add_parser("downloads", allow_abbrev=False)
    downloads.add_argument("--folder")
    downloads.add_argument("--max-mib", type=int)
    folders = actions.add_parser("folders", allow_abbrev=False)
    folders.add_argument("--junk")
    folders.add_argument("--trash")
    folders.add_argument("--reset", action="store_true")
    folders.add_argument("--env", action="store_true", help=env_help)
    guide = actions.add_parser("print", allow_abbrev=False)
    guide.add_argument("--client", required=True, choices=GUIDES)
    wizard = commands.add_parser("setup", help=setup_help, allow_abbrev=False)
    mode = wizard.add_mutually_exclusive_group()
    mode.add_argument("--env", action="store_true", help=env_help)
    mode.add_argument("--migrate", action="store_true", help=migrate_help)
    doctor = commands.add_parser("doctor", help=doctor_help, allow_abbrev=False)
    doctor.add_argument("--env", action="store_true", help=env_help)
    doctor.add_argument("--offline", action="store_true", help=offline_help)
    doctor.add_argument("--json", action="store_true", help=json_help)
    args = parser.parse_args()
    if args.command == "doctor":
        from .doctor import diagnose

        if not diagnose(installed, args.env, args.offline, args.json):
            sys.exit(1)
        return
    if args.command == "serve":
        from .server import main as serve

        serve(use_env=args.env)
    elif args.command in ("setup", "config", "credentials"):
        try:
            if args.command == "credentials":
                from .credentials import clear_credentials

                if args.env:
                    print_result(
                        "저장소와 환경변수를 변경하지 않았습니다. 부모 프로세스, 셸 설정 또는 "
                        "GUI 실행 환경에서 NAVER_MAIL_USERNAME과 NAVER_MAIL_APP_PASSWORD를 "
                        "직접 제거하고 앱을 다시 시작하세요."
                    )
                else:
                    print_result(clear_credentials(legacy=args.legacy))
            elif args.command == "config":
                if args.action == "backup":
                    profile.backup_settings()
                    print_result("config.backup.json에 메일 계정 일반 설정만 백업했습니다.")
                elif args.action == "downloads":
                    data = profile.download_settings(args.folder, args.max_mib)
                    try:
                        print(json.dumps(data, ensure_ascii=False))
                    except UnicodeEncodeError:
                        print(json.dumps(data))
                elif args.action == "folders":
                    from .setup import configure_folders

                    scope = configure_folders(args.junk, args.trash, args.reset, args.env)
                    output = json.dumps(scope, ensure_ascii=False, indent=2)
                    try:
                        print(output)
                    except UnicodeEncodeError:
                        print(json.dumps(scope, indent=2))
                    if scope["scope_status"] == "confirmation_required":
                        mode = " --env" if args.env else ""
                        print(
                            f"미확정. naver-mail config folders{mode} --junk 이름 --trash 이름",
                            file=sys.stderr,
                        )
                elif args.action == "print":
                    print_result(connection_guide(args.client))
                else:
                    show_config()
            elif args.env:
                from .credentials import environment_credentials
                from .mail import MailService

                MailService(environment_credentials()).check_connection()
                print(env_success)
            else:
                setup(args.migrate)
        except MailError as exc:
            sys.exit(str(exc))
        except (EOFError, KeyboardInterrupt, getpass.GetPassWarning, OSError, UnicodeError):
            sys.exit("입출력이 중단되었습니다. 로컬 터미널에서 naver-mail config로 확인하세요.")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
