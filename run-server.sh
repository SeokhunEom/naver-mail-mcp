#!/bin/sh
set -eu
task_root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export PYTHONPATH="$task_root/src"
exec "$task_root/.venv/bin/python" -m naver_mail.server
