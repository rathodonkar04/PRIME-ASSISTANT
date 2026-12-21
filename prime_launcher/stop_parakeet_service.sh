#!/usr/bin/env bash
set -euo pipefail

pid_file="${HOME}/prime_stt_lab/runtime/prime_parakeet_server.pid"

if [[ ! -f "${pid_file}" ]]; then
    echo "No launcher-owned Parakeet PID was found."
    exit 0
fi

server_pid="$(tr -d '[:space:]' < "${pid_file}")"

if [[ ! "${server_pid}" =~ ^[0-9]+$ ]]; then
    echo "Invalid Parakeet PID file; refusing to stop anything." >&2
    exit 1
fi

if ! kill -0 "${server_pid}" 2>/dev/null; then
    rm -f "${pid_file}"
    echo "Parakeet was already stopped."
    exit 0
fi

command_line="$(tr '\0' ' ' < "/proc/${server_pid}/cmdline")"

if [[ "${command_line}" != *prime_parakeet_server.py* ]]; then
    echo "PID does not belong to PRIME Parakeet; refusing to stop it." >&2
    exit 1
fi

kill -TERM "${server_pid}"

for _ in $(seq 1 50); do
    if ! kill -0 "${server_pid}" 2>/dev/null; then
        rm -f "${pid_file}"
        echo "Parakeet stopped."
        exit 0
    fi

    sleep 0.1
done

if kill -0 "${server_pid}" 2>/dev/null; then
    kill -KILL "${server_pid}"
fi

rm -f "${pid_file}"
echo "Parakeet stopped after the graceful timeout."
