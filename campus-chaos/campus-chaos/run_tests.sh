#!/bin/sh
# Chạy các nhóm test song song, mỗi nhóm tối đa 100 giây.
cd "$(dirname "$0")" || exit 1
out=$(mktemp -d); status=0; pids=""
group() { .venv/bin/python -m pytest -q --tb=short "$2" -k "$3" > "$out/$1" 2>&1 & pids="$pids $!"; }
group 1 backend/tests/test_run.py "every_template"
group 2 backend/tests/test_run.py "not every_template"
group 3 backend/tests/test_engine.py "test"
group 4 backend/tests/test_api.py "run_stream or insights"
group 5 backend/tests/test_api.py "not run_stream and not insights"
( sleep 100; kill $pids ) >/dev/null 2>&1 & guard=$!
for p in $pids; do wait "$p" || status=1; done
kill $guard 2>/dev/null
cat "$out"/*; exit $status
