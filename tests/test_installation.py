"""Exercise distribution artifacts through their installed public executable."""

import asyncio
import logging
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.mcp_contract import assert_mail_tools

ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd, env):
    return subprocess.run(
        args, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=180
    )


@pytest.fixture(scope="session")
def distributions(tmp_path_factory):
    destination = tmp_path_factory.mktemp("배포 산출물")
    result = run("uv", "build", "--out-dir", str(destination), cwd=ROOT, env=os.environ)
    assert result.returncode == 0, result.stderr
    return destination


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
    artifact = next(distributions.glob(request.param))
    result = run(
        "uv", "pip", "install", "--python", str(python), str(artifact), cwd=workspace, env=env
    )
    assert result.returncode == 0, result.stderr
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


def run_server_check(installed_cli, tmp_path, caplog, check, *, hooks=None):
    executable, workspace, env = installed_cli
    if hooks is not None:
        env = {**env, "PYTHONPATH": str(hooks)}
    stderr_path = tmp_path / "server.stderr"
    parameters = StdioServerParameters(
        command=executable, args=["serve"], cwd=str(workspace), env=env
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
        assert len((await session.list_tools()).tools) == 4

    run_server_check(installed_cli, tmp_path, caplog, discover)


def test_missing_hooks_prevent_mail_calls(installed_cli, tmp_path, caplog):
    async def unexpected_call(session, initialized):
        pytest.fail("Mail checks must not run without synthetic hooks")

    with pytest.raises(RuntimeError, match="Synthetic IMAP and keychain hooks missing"):
        run_server_check(installed_cli, tmp_path, caplog, unexpected_call, hooks=tmp_path)


@pytest.mark.parametrize("mode", ["legacy", "setup", "migrate"])
def test_installed_stdio_mail_tools(installed_cli, tmp_path, caplog, mode):
    hooks = tmp_path / "테스트 경계 대체"
    hooks.mkdir()
    shutil.copyfile(ROOT / "tests/installed_sitecustomize.py", hooks / "sitecustomize.py")
    shutil.copyfile(ROOT / "tests/fakes.py", hooks / "fixture_imap.py")
    if mode != "legacy":
        executable, workspace, env = installed_cli
        args = ["setup", "--migrate"] if mode == "migrate" else ["setup"]
        for command in (args, ["config"]):
            result = subprocess.run(
                [executable, *command],
                input="Reader\n",
                cwd=workspace,
                env={**env, "PYTHONPATH": str(hooks)},
                text=True,
                capture_output=True,
                encoding="utf-8",
                timeout=20,
            )
            assert result.returncode == 0, result.stderr
            assert "reader@naver.com" in result.stdout
            assert "synthetic-secret" not in result.stdout + result.stderr
            (hooks / "ready").unlink()
        assert "synthetic-secret" not in (hooks / "user/config.json").read_text()
    run_server_check(installed_cli, tmp_path, caplog, assert_mail_tools, hooks=hooks)
