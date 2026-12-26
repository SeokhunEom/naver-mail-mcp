#!/bin/zsh
set -u
task_root=${0:A:h:h}
exec "$task_root/.venv/bin/python" "$task_root/scripts/check_keychain.py"
