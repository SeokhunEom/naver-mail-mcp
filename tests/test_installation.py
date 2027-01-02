"""Exercise distribution artifacts through their installed public executable."""

import asyncio
import hashlib
import json
import logging
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.mcp_contract import MAIL_TOOLS, assert_mail_tools

ROOT = Path(__file__).resolve().parents[1]
AVAILABLE_STORES = ["macos", "windows"] + (["linux"] if sys.platform == "linux" else [])
CLAUDE_ADD = ["claude", "mcp", "add", "--transport", "stdio", "--scope", "user"]


def run(*args, cwd, env):
    return subprocess.run(
        args, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=180
    )


@pytest.fixture(scope="session")
def distributions(tmp_path_factory):
    if supplied := os.environ.get("NAVER_MAIL_TEST_DIST"):
        return Path(supplied).resolve(strict=True)
    destination = tmp_path_factory.mktemp("배포 산출물")
    result = run("uv", "build", "--out-dir", str(destination), cwd=ROOT, env=os.environ)
    assert result.returncode == 0, result.stderr
    return destination


def test_source_distribution_includes_release_documents(distributions):
    (sdist,) = distributions.glob("*.tar.gz")
    with tarfile.open(sdist) as archive:
        for name in (
            "README.md",
            "CHANGELOG.md",
            "LICENSE",
            "NOTICE.md",
            "docs/prerelease.md",
            "docs/first-use.md",
            "docs/candidate-0.1.0.md",
            "docs/macos-codex.md",
            "docs/windows-claude-desktop.md",
            "docs/linux-claude-code.md",
        ):
            document = archive.extractfile(f"{sdist.name.removesuffix('.tar.gz')}/{name}")
            assert document is not None
            assert (
                document.read().decode().splitlines()
                == (ROOT / name).read_text(encoding="utf-8").splitlines()
            )


@pytest.fixture(scope="session", params=["*.whl", "*.tar.gz"], ids=["wheel", "sdist"])
def installed_cli(request, distributions, tmp_path_factory):
    workspace = tmp_path_factory.mktemp("저장소 밖 실행")
    environment = workspace / "설치 환경"
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    env["PYTHONUTF8"] = "1"
    result = run("uv", "venv", "--python", sys.executable, str(environment), cwd=workspace, env=env)
    assert result.returncode == 0, result.stderr
    scripts = environment / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    (artifact,) = distributions.glob(request.param)
    result = run(
        "uv", "pip", "install", "--python", str(python), str(artifact), cwd=workspace, env=env
    )
    assert result.returncode == 0, result.stderr
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        packages = run("uv", "pip", "freeze", "--python", str(python), cwd=workspace, env=env)
        assert packages.returncode == 0, packages.stderr
        with Path(summary).open("a", encoding="utf-8") as report:
            print(f"### {artifact.name} · Python {sys.version.split()[0]}", file=report)
            print("~~~", file=report)
            for line in packages.stdout.splitlines():
                if "==" in line:
                    print(line, file=report)
            print("~~~", file=report)
    executable = shutil.which("naver-mail", path=str(scripts))
    assert executable is not None, "The distribution must install the naver-mail command"
    return executable, workspace, env


def test_installed_help_and_version_outside_repository(installed_cli):
    executable, workspace, env = installed_cli
    help_result = run(executable, "--help", cwd=workspace, env=env)
    assert help_result.returncode == 0, help_result.stderr
    assert "serve" in help_result.stdout
    assert not help_result.stderr
    version_result = run(executable, "--version", cwd=workspace, env=env)
    assert version_result.returncode == 0, version_result.stderr
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    assert version_result.stdout.strip() == f"naver-mail {version}"
    assert not version_result.stderr


def test_installed_help_with_legacy_stdout(installed_cli):
    executable, workspace, env = installed_cli
    result = run(
        executable,
        "--help",
        cwd=workspace,
        env={**env, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"},
    )
    assert result.returncode == 0, result.stderr
    assert "Run the MCP server over stdio" in result.stdout
    assert not result.stderr


def run_server_check(installed_cli, tmp_path, caplog, check, *, hooks=None, args=("serve",)):
    executable, workspace, env = installed_cli
    if hooks is not None:
        (hooks / "ready").unlink(missing_ok=True)
        env = {**env, "PYTHONPATH": str(hooks)}
    stderr_path = tmp_path / "server.stderr"
    parameters = StdioServerParameters(
        command=executable, args=list(args), cwd=str(workspace), env=env
    )

    async def exercise():
        with stderr_path.open("w", encoding="utf-8") as stderr:
            async with asyncio.timeout(20), stdio_client(parameters, errlog=stderr) as streams:
                async with ClientSession(*streams) as session:
                    initialized = await session.initialize()
                    # Python can continue after a sitecustomize import error.
                    if hooks is not None and not (hooks / "ready").is_file():
                        return False
                    await check(session, initialized)
                    return True

    if not asyncio.run(exercise()):
        raise RuntimeError(
            "Synthetic IMAP and keychain hooks missing: " + stderr_path.read_text(encoding="utf-8")
        )
    assert not stderr_path.read_text(encoding="utf-8")
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_installed_server_discovers_tools_without_credentials(installed_cli, tmp_path, caplog):
    async def discover(session, initialized):
        assert {tool.name for tool in (await session.list_tools()).tools} == MAIL_TOOLS

    run_server_check(installed_cli, tmp_path, caplog, discover)


def test_missing_hooks_prevent_mail_calls(installed_cli, tmp_path, caplog):
    async def unexpected_call(session, initialized):
        pytest.fail("Mail checks must not run without synthetic hooks")

    with pytest.raises(RuntimeError, match="Synthetic IMAP and keychain hooks missing"):
        run_server_check(installed_cli, tmp_path, caplog, unexpected_call, hooks=tmp_path)


@pytest.fixture
def hooks(tmp_path):
    hooks = tmp_path / "테스트 경계 대체"
    hooks.mkdir()
    # Python continues after ordinary sitecustomize import errors. Fail closed
    # before the installed CLI can attempt a real login.
    (hooks / "sitecustomize.py").write_text(
        "try:\n    import installed_hooks\n"
        "except Exception:\n    raise SystemExit('Synthetic hooks unavailable') from None\n",
        encoding="utf-8",
    )
    shutil.copyfile(ROOT / "tests/installed_sitecustomize.py", hooks / "installed_hooks.py")
    shutil.copyfile(ROOT / "tests/fakes.py", hooks / "fixture_imap.py")
    return hooks


@pytest.mark.parametrize(
    "mode",
    ["legacy", "setup", "migrate", "windows"] + (["linux"] if sys.platform == "linux" else []),
)
def test_installed_stdio_mail_tools(installed_cli, tmp_path, caplog, mode, hooks):
    config = hooks / "user/config.json"
    if mode in {"linux", "windows"}:
        (hooks / mode).touch()
        config = hooks / "사용자 설정/naver-mail-mcp/config.json"
    if mode != "legacy":
        executable, workspace, env = installed_cli
        args = ["setup", "--migrate"] if mode == "migrate" else ["setup"]
        for command in (args, ["config"]):
            argv = [executable, *command]
            if mode == "windows" and os.name == "nt" and command == ["config"]:
                assert Path(executable).suffix.lower() == ".exe"
                argv = [
                    "pwsh",
                    "-NoProfile",
                    "-Command",
                    "$ErrorActionPreference = 'Stop'; "
                    "$mail = (Get-Command naver-mail.exe -CommandType Application "
                    "-TotalCount 1).Source; "
                    "if ($mail -ne $env:EXPECTED_CLI) { throw 'Unexpected CLI path' }; "
                    "& $mail config; exit $LASTEXITCODE",
                ]
                env = {
                    **env,
                    "EXPECTED_CLI": executable,
                    "PATH": str(Path(executable).parent) + os.pathsep + env["PATH"],
                }
            result = subprocess.run(
                argv,
                input="Reader\n",
                cwd=workspace,
                env={**env, "PYTHONPATH": str(hooks)},
                text=True,
                capture_output=True,
                encoding="utf-8",
                timeout=20,
            )
            assert result.returncode == 0, result.stderr
            if command == ["config"]:
                assert "reader@naver.com" in result.stdout
            else:
                assert "설정 완료" in result.stdout
                assert "reader@" not in result.stdout + result.stderr
            assert "synthetic-secret" not in result.stdout + result.stderr
            (hooks / "ready").unlink()
        assert "synthetic-secret" not in config.read_text()
        if mode == "windows":
            assert "windows-credential-manager" in result.stdout
        if mode == "linux":
            assert "linux-gnome-keyring" in result.stdout
    executable, workspace, env = installed_cli
    report = run(
        executable, "doctor", "--json", cwd=workspace, env={**env, "PYTHONPATH": str(hooks)}
    )
    assert report.returncode == 0, report.stdout
    assert not report.stderr
    assert "reader" not in report.stdout and "synthetic-secret" not in report.stdout
    assert json.loads(report.stdout)["steps"][-1]["status"] == "ok"
    run_server_check(installed_cli, tmp_path, caplog, assert_mail_tools, hooks=hooks)


def test_setup_stops_if_synthetic_imap_cannot_load(installed_cli, hooks):
    executable, workspace, env = installed_cli
    (hooks / "fixture_imap.py").unlink()
    result = run(
        executable,
        "setup",
        "--env",
        cwd=workspace,
        env={
            **env,
            "PYTHONPATH": str(hooks),
            "NAVER_MAIL_USERNAME": "invalid address",
            "NAVER_MAIL_APP_PASSWORD": "synthetic-secret",
        },
    )
    assert result.returncode != 0
    assert "Synthetic hooks unavailable" in result.stderr
    assert "env_invalid" not in result.stderr


def test_installed_environment_selection(installed_cli, tmp_path, caplog, hooks):
    executable, workspace, env = installed_cli
    env = {
        **env,
        "PYTHONPATH": str(hooks),
        "NAVER_MAIL_USERNAME": "temporary",
        "NAVER_MAIL_APP_PASSWORD": "environment-secret",
    }
    cli = (executable, workspace, env)
    # Even a complete environment cannot override the default Keychain.
    run_server_check(cli, tmp_path, caplog, assert_mail_tools, hooks=hooks)
    (hooks / "expect_environment").touch()
    (hooks / "ready").unlink()
    result = run(executable, "setup", "--env", cwd=workspace, env=env)
    assert result.returncode == 0, result.stderr
    assert "environment-secret" not in result.stdout + result.stderr
    assert "temporary" not in result.stdout + result.stderr
    (hooks / "ready").unlink()
    legacy = run(
        executable,
        "setup",
        "--env",
        cwd=workspace,
        env={
            **env,
            "PYTHONIOENCODING": "cp1252",
            "PYTHONUTF8": "0",
        },
    )
    assert legacy.returncode == 0, legacy.stderr
    assert "serve --env" in legacy.stdout and "environment-secret" not in legacy.stdout
    assert not (hooks / "user/config.json").exists()
    assert not (hooks / "entry").exists()
    run_server_check(cli, tmp_path, caplog, assert_mail_tools, hooks=hooks, args=["serve", "--env"])


@pytest.mark.parametrize(
    ("password", "code"),
    [
        (None, "env_missing"),
        ("broken secret", "env_invalid"),
        ("rejected-secret", "auth_failed"),
    ],
)
def test_installed_environment_errors(installed_cli, tmp_path, caplog, hooks, password, code):
    executable, workspace, env = installed_cli
    env = {**env, "PYTHONPATH": str(hooks), "NAVER_MAIL_USERNAME": "temporary"}
    env.pop("NAVER_MAIL_APP_PASSWORD", None)
    if password is not None:
        env["NAVER_MAIL_APP_PASSWORD"] = password
    (hooks / "expect_environment").touch()
    result = run(executable, "setup", "--env", cwd=workspace, env=env)
    assert result.returncode == 1
    assert f"[{code}]" in result.stderr
    assert "temporary" not in result.stdout + result.stderr
    assert not password or password not in result.stdout + result.stderr

    async def check(session, initialized):
        invalid = await session.call_tool("naver_read_mail", {"message_ref": "bad"})
        assert invalid.structuredContent["code"] == "invalid_reference"
        response = await session.call_tool("naver_check_connection")
        assert response.isError
        output = response.model_dump_json()
        assert f"[{code}]" in output
        assert "temporary" not in output
        assert not password or password not in output

    run_server_check(
        (executable, workspace, env), tmp_path, caplog, check, hooks=hooks, args=["serve", "--env"]
    )


def test_installed_doctor_failure_with_legacy_stdout(installed_cli):
    executable, workspace, env = installed_cli
    result = run(
        executable,
        "doctor",
        "--env",
        "--offline",
        cwd=workspace,
        env={
            **env,
            "PYTHONIOENCODING": "cp1252",
            "NAVER_MAIL_USERNAME": "",
            "NAVER_MAIL_APP_PASSWORD": "private-secret",
        },
    )
    assert result.returncode == 1 and not result.stderr
    assert "[env_missing]" in result.stdout and "환경" in result.stdout
    assert "private" not in result.stdout


@pytest.mark.parametrize("encoding,reader", [("cp949", "cp949"), ("cp1252", "utf-8")])
def test_installed_doctor_offline_with_legacy_stdout(installed_cli, encoding, reader):
    executable, workspace, env = installed_cli
    result = subprocess.run(
        [executable, "doctor", "--env", "--offline"],
        cwd=workspace,
        env={
            **env,
            "PYTHONIOENCODING": encoding,
            "NAVER_MAIL_USERNAME": "reader",
            "NAVER_MAIL_APP_PASSWORD": "private-secret",
        },
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0 and not result.stderr
    assert "오프라인" in result.stdout.decode(reader)


@pytest.fixture
def guide_cli(installed_cli, tmp_path):
    executable, _, env = installed_cli
    folder = tmp_path / "한글 O'Brien’s & $test (1)"
    folder.mkdir()
    launcher = folder / Path(executable).name
    shutil.copy2(executable, launcher)
    home = tmp_path / "home"
    env = {
        **env,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "APPDATA": str(home),
        "XDG_CONFIG_HOME": str(home),
        "CODEX_HOME": str(home / ".codex"),
        "NAVER_MAIL_USERNAME": "private@example.com",
        "NAVER_MAIL_APP_PASSWORD": "private-password",
    }
    files = [
        home / ".codex/config.toml",
        home / ".claude.json",
        home / "Library/Application Support/Claude/claude_desktop_config.json",
        home / "Claude/claude_desktop_config.json",
        tmp_path / ".mcp.json",
    ]
    for file in files:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"existing naver-mail")

    def guide(client):
        result = run(launcher, "config", "print", "--client", client, cwd=tmp_path, env=env)
        assert result.returncode == 0, result.stderr
        assert not result.stderr
        assert "private-password" not in result.stdout
        assert "private@example.com" not in result.stdout
        assert all(file.read_bytes() == b"existing naver-mail" for file in files)
        return result.stdout

    return launcher, guide


def code_block(output, language):
    return output.split(f"```{language}\n", 1)[1].split("\n```", 1)[0]


def test_desktop_guide(guide_cli):
    launcher, guide = guide_cli
    output = guide("claude-desktop")
    config = json.loads(code_block(output, "json"))
    assert config == {"mcpServers": {"naver-mail": {"command": str(launcher), "args": ["serve"]}}}
    for hint in ("macOS", "Windows", "Linux", "완전히 종료", "Connectors", "다른 이름"):
        assert hint in output


@pytest.mark.parametrize("client", ["codex", "claude-code"])
def test_registration_guide(guide_cli, client):
    launcher, guide = guide_cli
    output = guide(client)
    if client == "codex":
        prefix = ["codex", "mcp", "add"]
        assert "codex mcp remove naver-mail" in output
        assert "CODEX_HOME" in output and "--scope" not in output
        config = tomllib.loads(code_block(output, "toml"))
        assert config["mcp_servers"]["naver-mail"] == {"command": str(launcher), "args": ["serve"]}
    else:
        prefix = CLAUDE_ADD
        assert "claude mcp remove --scope user naver-mail" in output
        assert "local" in output and ".mcp.json" in output
    registration_server(output, prefix, launcher)


def registration_server(output, prefix, launcher):
    line = next(line for line in output.splitlines() if line.startswith(" ".join(prefix)))
    if os.name == "nt":
        # Exercise PowerShell's native argument passing with a harmless argv recorder.
        recorder = "python -c 'import json,sys;print(json.dumps(sys.argv[1:]))' "
        result = subprocess.check_output(
            ["pwsh", "-NoProfile", "-Command", recorder + line], encoding="utf-8"
        )
        argv = json.loads(result)
    else:
        argv = shlex.split(line)
    assert argv == [*prefix, "naver-mail", "--", str(launcher), "serve"]
    return {"command": argv[-2], "args": argv[-1:]}


def test_generic_guide(guide_cli):
    launcher, guide = guide_cli
    output = guide("generic")
    data = json.loads(code_block(output, "json"))
    assert data == {"transport": "stdio", "command": str(launcher), "args": ["serve"]}
    for hint in ("공식 문서", "지원하지", "실행하지", "변경하지", "비밀번호", "해제", "재시작"):
        assert hint in output


def test_guide_rejects_uvx_cache_but_keeps_installed_launcher(installed_cli, tmp_path):
    executable, _, env = installed_cli
    for folder in ("archive-v0/random", "archive-vacation"):
        launcher = tmp_path / folder / Path(executable).name
        launcher.parent.mkdir(parents=True)
        shutil.copy2(executable, launcher)
        result = run(
            launcher,
            "config",
            "print",
            "--client",
            "codex",
            cwd=tmp_path,
            env={**env, "PYTHONIOENCODING": "cp1252"},
        )
        if folder == "archive-vacation":
            assert result.returncode == 0
            assert str(launcher) in result.stdout
        else:
            assert result.returncode != 0
            assert "uv tool install" in result.stderr
            assert not result.stdout


def test_folder_scope_confirmation(installed_cli, tmp_path, caplog, hooks):
    executable, workspace, env = installed_cli
    env = {**env, "PYTHONPATH": str(hooks)}
    (hooks / "ambiguous").touch()
    setup = run(executable, "setup", "--migrate", cwd=workspace, env=env)
    assert setup.returncode == 0, setup.stderr

    def command(*args):
        (hooks / "ready").unlink(missing_ok=True)
        return run(executable, "config", "folders", *args, cwd=workspace, env=env)

    def check_scope(status, *args):
        result = command(*args)
        assert result.returncode == 0, result.stderr
        scope = json.loads(result.stdout)
        assert scope["scope_status"] == status
        assert "parent" not in result.stdout
        assert scope["unsupported_count"] == 1

        async def compare(session, initialized):
            response = await session.call_tool("naver_list_folders")
            assert not response.isError
            assert response.structuredContent == scope

        run_server_check(installed_cli, tmp_path, caplog, compare, hooks=hooks)
        return {f["name"]: f["included_by_default"] for f in scope["folders"]}

    pending = check_scope("confirmation_required")
    assert pending["스팸메일함"] is None
    assert pending["Spam"] is None
    confirmed = check_scope("user", "--junk", "스팸메일함", "--trash", "휴지통")
    assert confirmed == {"INBOX": True, "Spam": True, "스팸메일함": False, "휴지통": False}
    invalid = command("--junk", "parent", "--trash", "휴지통")
    assert invalid.returncode and "invalid_exclusions" in invalid.stderr
    assert json.loads(command().stdout)["scope_status"] == "user"
    (hooks / "renamed").touch()
    assert check_scope("confirmation_required")["변경됨"] is None
    config = hooks / "user/folders.json"
    data = json.loads(config.read_text())
    del data["account"]
    config.write_text(json.dumps(data))
    broken = command()
    assert broken.returncode and "config_invalid" in broken.stderr

    async def check_error(session, initialized):
        result = await session.call_tool("naver_list_folders")
        assert result.isError and result.structuredContent["code"] == "config_invalid"

    run_server_check(installed_cli, tmp_path, caplog, check_error, hooks=hooks)


def test_env_folder_confirmation(installed_cli, tmp_path, caplog, hooks):
    executable, workspace, env = installed_cli
    env = {
        **env,
        "PYTHONPATH": str(hooks),
        "NAVER_MAIL_USERNAME": "temporary",
        "NAVER_MAIL_APP_PASSWORD": "environment-secret",
    }
    (hooks / "expect_environment").touch()
    (hooks / "ambiguous").touch()
    result = run(
        executable,
        "config",
        "folders",
        "--env",
        "--junk",
        "스팸메일함",
        "--trash",
        "휴지통",
        cwd=workspace,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["scope_status"] == "user"
    assert not (hooks / "user/config.json").exists()
    saved = (hooks / "user/folders.json").read_text()
    assert "temporary" not in saved and "environment-secret" not in saved

    async def compare(session, initialized):
        response = await session.call_tool("naver_list_folders")
        assert response.structuredContent == json.loads(result.stdout)

    run_server_check(
        (executable, workspace, env),
        tmp_path,
        caplog,
        compare,
        hooks=hooks,
        args=["serve", "--env"],
    )


def test_download_settings(installed_cli, tmp_path):
    executable, cwd, env = installed_cli
    home = str(tmp_path.resolve())
    env = dict(env, HOME=home, USERPROFILE=home, APPDATA=home, XDG_CONFIG_HOME=home)

    def config(*args):
        return run(executable, "config", "downloads", *args, cwd=cwd, env=env)

    folder = tmp_path.resolve() / "받은 파일"
    saved = config("--folder", str(folder), "--max-mib", "1")
    assert saved.returncode == 0, saved.stderr
    for args in [("--folder", "../bad"), ("--max-mib", "26"), ("--max-mib", "0")]:
        assert config(*args).returncode != 0
    assert json.loads(config().stdout) == {"folder": str(folder), "max_mib": 1}


def synthetic_profile(hooks, store):
    (hooks / store).touch()
    return hooks / (
        "user/config.json" if store == "macos" else "사용자 설정/naver-mail-mcp/config.json"
    )


def account_command(installed_cli, hooks, *args, error=None):
    executable, workspace, env = installed_cli
    result = subprocess.run(
        [executable, *args],
        input="reader\n",
        cwd=workspace,
        env={**env, "PYTHONPATH": str(hooks)},
        text=True,
        capture_output=True,
        encoding="utf-8",
        timeout=20,
    )
    (hooks / "ready").unlink()
    assert result.returncode == (1 if error else 0), result.stderr
    if error:
        assert error in result.stderr
    assert "synthetic-secret" not in result.stdout + result.stderr
    return result.stdout


@pytest.mark.parametrize("store", AVAILABLE_STORES)
def test_installed_clear(installed_cli, hooks, store):
    config = synthetic_profile(hooks, store)
    ai = hooks / "mcp.json"
    ai.write_bytes(b"other registration")
    folder = hooks / "downloads"
    folder.mkdir()
    attachment = folder / "mail.txt"
    attachment.write_bytes(b"keep")

    def command(*args):
        return account_command(installed_cli, hooks, *args)

    command("setup")
    command("config", "downloads", "--folder", str(folder))
    previous = {file: file.read_bytes() for file in config.parent.glob("*.json")}
    assert "삭제 완료" in command("credentials", "clear")
    assert not (hooks / "entry").exists()
    assert "store_missing" in command("credentials", "clear")
    assert {file: file.read_bytes() for file in config.parent.glob("*.json")} == previous
    assert ai.read_bytes() == b"other registration"
    assert attachment.read_bytes() == b"keep"


def test_tool_upgrade_and_rollback(distributions, hooks, tmp_path):
    store = {"win32": "windows", "linux": "linux"}.get(sys.platform, "macos")
    config = synthetic_profile(hooks, store)
    project = (ROOT / "pyproject.toml").read_text("utf-8")
    version = tomllib.loads(project)["project"]["version"]
    if supplied := os.environ.get("NAVER_MAIL_PREVIOUS_DIST"):
        previous_version = "0.1.0rc2"
        (previous,) = Path(supplied).resolve(strict=True).glob("*.whl")
        assert hashlib.sha256(previous.read_bytes()).hexdigest() == (
            "aa4065c07d264eb4ef4129e227d2dee3d3cdc8dec38578742c771d9e4b8e11ea"
        )
    else:
        # Offline development fallback only. CI always supplies the published wheel.
        previous_version = "0.0.0"
        source = tmp_path / "이전 버전"
        shutil.copytree(ROOT / "src", source / "src")
        for name in ("README.md", "LICENSE", "NOTICE.md"):
            shutil.copy(ROOT / name, source)
        (source / "pyproject.toml").write_text(
            project.replace(f'version = "{version}"', f'version = "{previous_version}"'),
            encoding="utf-8",
        )
        result = run("uv", "build", "--wheel", cwd=source, env=os.environ)
        assert result.returncode == 0, result.stderr
        (previous,) = (source / "dist").glob("*.whl")
    bins = tmp_path / "도구 경로"
    env = {
        **os.environ,
        "UV_TOOL_DIR": str(tmp_path / "tools"),
        "UV_TOOL_BIN_DIR": str(bins),
        "PYTHONUTF8": "1",
    }
    env.pop("PYTHONPATH", None)

    def tool(*args):
        result = run("uv", "tool", *args, cwd=tmp_path, env=env)
        assert result.returncode == 0, result.stderr

    def command(*args, error=None):
        executable = shutil.which("naver-mail", path=str(bins))
        assert executable and Path(executable).parent == bins
        return account_command((executable, tmp_path, env), hooks, *args, error=error)

    def install(artifact, expected):
        tool("install", "--reinstall", "--python", sys.executable, str(artifact))
        assert command("--version").strip() == f"naver-mail {expected}"

    (wheel,) = distributions.glob("*.whl")
    install(previous, previous_version)
    command("setup")
    folder = tmp_path.resolve() / "받은 파일"
    folder.mkdir()
    existing = folder / "report.bin"
    existing.write_bytes(b"keep")
    command("config", "downloads", "--folder", str(folder))
    downloads = config.with_name("downloads.json")
    location = downloads.read_bytes()
    original = config.read_bytes()
    command("config", "backup")
    command("config", "backup", error="backup_exists")
    backup = config.with_name("config.backup.json")
    assert backup.read_bytes() == original and b"synthetic-secret" not in original
    (sdist,) = distributions.glob("*.tar.gz")
    for package in (wheel, sdist):
        for artifact, expected in ((package, version), (previous, previous_version)):
            install(artifact, expected)
            command("doctor", "--offline")
            assert config.read_bytes() == backup.read_bytes() == original
            assert downloads.read_bytes() == location and existing.read_bytes() == b"keep"
    future = json.dumps({**json.loads(original), "version": 2})
    config.write_text(future)
    install(sdist, version)
    for args in [("config", "backup"), ("setup",), ("credentials", "clear")]:
        command(*args, error="config_version")
    assert config.read_text() == future and backup.read_bytes() == original
    config.rename(config.with_name("config.future.json"))
    shutil.copyfile(backup, config)
    command("doctor", "--offline")
    tool("uninstall", "naver-mail-mcp")
    assert not shutil.which("naver-mail", path=str(bins))
    assert config.read_bytes() == original
    assert (hooks / "entry").read_text() == json.loads(original)["entry"]


def test_credential_results_with_legacy_stdout(installed_cli, hooks):
    config = synthetic_profile(hooks, "macos")
    account_command(installed_cli, hooks, "setup")
    executable, workspace, env = installed_cli
    legacy = executable, workspace, {**env, "PYTHONIOENCODING": "cp1252"}
    assert "config.backup.json" in account_command(legacy, hooks, "config", "backup")
    assert config.with_name("config.backup.json").exists()
    assert "NAVER_MAIL_USERNAME" in account_command(legacy, hooks, "credentials", "clear", "--env")
    assert "삭제 완료" in account_command(legacy, hooks, "credentials", "clear")
    assert not (hooks / "entry").exists()


@pytest.mark.parametrize("store", AVAILABLE_STORES)
@pytest.mark.parametrize("collision", [False, True], ids=["new", "duplicate"])
def test_installed_attachment_download(installed_cli, hooks, tmp_path, caplog, store, collision):
    config = synthetic_profile(hooks, store)
    (hooks / "attachment").touch()
    folder = tmp_path.resolve() / "받은 파일"
    account_command(installed_cli, hooks, "setup")
    account_command(installed_cli, hooks, "config", "downloads", "--folder", str(folder))
    original = config.read_bytes()
    existing = folder / "report.bin"
    expected = existing
    if collision:
        folder.mkdir(exist_ok=True)
        existing.write_bytes(b"keep")
        expected = folder / "report (1).bin"
    client = "claude-code" if store == "linux" else "claude-desktop"
    guide = account_command(installed_cli, hooks, "config", "print", "--client", client)
    if client == "claude-code":
        server = registration_server(guide, CLAUDE_ADD, installed_cli[0])
    else:
        server = json.loads(code_block(guide, "json"))["mcpServers"]["naver-mail"]

    async def download(session, initialized):
        found = await session.call_tool("naver_search_mail", {"query": "일정", "limit": 1})
        args = {"message_ref": found.structuredContent["messages"][0]["message_ref"]}
        read = await session.call_tool("naver_read_mail", args)
        assert "내일 오전 10시" in read.structuredContent["body"]
        listed = await session.call_tool("naver_list_attachments", args)
        (item,) = listed.structuredContent["attachments"]
        args["attachment_ref"] = item["attachment_ref"]
        result = await session.call_tool("naver_download_attachment", args)
        assert not result.isError, result
        assert Path(result.structuredContent["path"]) == expected

    _, workspace, env = installed_cli
    cli = (server["command"], workspace, env)
    run_server_check(cli, tmp_path, caplog, download, hooks=hooks, args=server["args"])
    if collision:
        assert existing.read_bytes() == b"keep"
    assert expected.read_bytes() == b"Hello\0"
    assert config.read_bytes() == original


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux SecretStorage")
def test_linux_doctor_recovers_without_replacing_credentials(installed_cli, hooks):
    config = synthetic_profile(hooks, "linux")
    account_command(installed_cli, hooks, "setup")
    original = config.read_bytes()
    executable, workspace, env = installed_cli
    for code in ("store_session", "store_locked"):
        fault = hooks / code
        fault.touch()
        result = run(
            executable,
            "doctor",
            "--offline",
            "--json",
            cwd=workspace,
            env={**env, "PYTHONPATH": str(hooks)},
        )
        (hooks / "ready").unlink()
        assert result.returncode == 1
        assert not result.stderr and "synthetic-secret" not in result.stdout
        (failed,) = [s for s in json.loads(result.stdout)["steps"] if s["status"] == "failed"]
        assert (failed["stage"], failed["code"]) == ("credentials", code)
        fault.unlink()
        account_command(installed_cli, hooks, "doctor", "--offline")
        assert config.read_bytes() == original


def test_candidate_release_contract(distributions):
    from email.parser import BytesParser
    from zipfile import ZipFile

    (wheel,) = distributions.glob("*.whl")
    (sdist,) = distributions.glob("*.tar.gz")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    version = project["version"]
    assert version == "0.1.0"
    assert wheel.name == f"naver_mail_mcp-{version}-py3-none-any.whl"
    assert sdist.name == f"naver_mail_mcp-{version}.tar.gz"
    readme = (ROOT / "README.md").read_text("utf-8")
    for package in (wheel, sdist):
        assert f'uv tool install --python 3.11 "./{package.name}"' in readme
    assert f'uv tool install --python 3.11 --reinstall "./{wheel.name}"' in readme
    assert f"## v{version} ·" in (ROOT / "CHANGELOG.md").read_text("utf-8")
    with ZipFile(wheel) as archive:
        info = f"naver_mail_mcp-{version}.dist-info"
        metadata = BytesParser().parsebytes(archive.read(f"{info}/METADATA"))
        assert metadata["Version"] == version
        assert metadata["License-Expression"] == "MIT"
        assert metadata.get_payload(decode=True).decode().splitlines() == readme.splitlines()
        for name in ("LICENSE", "NOTICE.md"):
            assert (
                archive.read(f"{info}/licenses/{name}").splitlines()
                == (ROOT / name).read_bytes().splitlines()
            )
        assert b"Seokhun Eom" in archive.read(f"{info}/licenses/LICENSE")
