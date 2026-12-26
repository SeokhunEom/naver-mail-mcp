#!/bin/zsh
set -eu
task_root=${0:A:h}
export PYTHONPATH="$task_root/src"
"$task_root/.venv/bin/python" -m naver_mail.cli setup
