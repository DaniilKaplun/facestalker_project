#!/usr/bin/env bash
set -uo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
python3 -u src/sweep_servo.py 2>&1 | tee servo-sweep.log
result=${PIPESTATUS[0]}
echo "Exit code: $result"
read -r -p 'Press Enter to close...' answer
exit "$result"
