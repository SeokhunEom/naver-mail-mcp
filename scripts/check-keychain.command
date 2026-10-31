#!/bin/zsh
set -u
task_root=${0:A:h:h}
mkdir -p "$task_root/.state"
"$task_root/.venv/bin/python" "$task_root/scripts/check_keychain.py" > "$task_root/.state/keychain-probe.txt" 2>&1
task_status=$?
cat "$task_root/.state/keychain-probe.txt"
print "$task_status" > "$task_root/.state/keychain-probe.exit"
print "진단이 끝났습니다. 위 결과를 확인한 뒤 이 창을 닫으셔도 됩니다."
