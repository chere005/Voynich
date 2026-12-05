#!/bin/bash
set -eu

cd -- "$(dirname -- "$0")"
address='http://127.0.0.1:8769'

serving_manuscript() {
    /usr/bin/curl --noproxy '*' -fsSI --max-time 1 "$address/" 2>/dev/null |
        /usr/bin/grep -iq '^Server: ManuscriptWorkspace '
}

if serving_manuscript; then
    /usr/bin/open "$address/"
    exit 0
fi

python3 -m web &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

for attempt in {1..40}; do
    if serving_manuscript; then
        /usr/bin/open "$address/"
        wait "$server_pid"
        exit 0
    fi
    if ! kill -0 "$server_pid" 2>/dev/null; then
        wait "$server_pid"
        exit 1
    fi
    sleep 0.25
done

printf '%s\n' 'The manuscript workspace did not start on port 8769.' >&2
exit 1
