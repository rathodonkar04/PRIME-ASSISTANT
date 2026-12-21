#!/usr/bin/env bash
set -euo pipefail

lab_directory="${HOME}/prime_stt_lab"
venv_directory="${lab_directory}/.venv_nemo3"
runtime_directory="${lab_directory}/runtime"
log_directory="${lab_directory}/logs"
pid_file="${runtime_directory}/prime_parakeet_server.pid"
log_file="${log_directory}/prime_parakeet_runtime.log"

if [[ ! -d "${lab_directory}" ]]; then
    echo "Missing PRIME STT lab: ${lab_directory}" >&2
    exit 1
fi

if [[ ! -f "${venv_directory}/bin/activate" ]]; then
    echo "Missing NeMo environment: ${venv_directory}" >&2
    exit 1
fi

if [[ ! -f "${lab_directory}/prime_parakeet_server.py" ]]; then
    echo "Missing Parakeet server script." >&2
    exit 1
fi

mkdir -p "${runtime_directory}" "${log_directory}"

if [[ -f "${pid_file}" ]]; then
    existing_pid="$(tr -d '[:space:]' < "${pid_file}")"

    if [[ "${existing_pid}" =~ ^[0-9]+$ ]] \
        && kill -0 "${existing_pid}" 2>/dev/null; then
        existing_command="$(
            tr '\0' ' ' < "/proc/${existing_pid}/cmdline"
        )"

        if [[ "${existing_command}" == *prime_parakeet_server.py* ]]; then
            echo "Parakeet is already running as PID ${existing_pid}." >&2
            exit 73
        fi
    fi

    rm -f "${pid_file}"
fi

cd "${lab_directory}"
source "${venv_directory}/bin/activate"

export HF_HOME="${lab_directory}/model_cache/huggingface"
export NEMO_CACHE_DIR="${lab_directory}/model_cache/nemo"
export PYTHONUNBUFFERED=1
export HF_HUB_OFFLINE=1
export PRIME_PARAKEET_CHECKPOINT="${lab_directory}/parakeet-unified-en-0.6b.nemo"
if [[ ! -s "${PRIME_PARAKEET_CHECKPOINT}" ]]; then
    echo "Missing local Parakeet checkpoint." >&2
    exit 1
fi

mkdir -p "${HF_HOME}" "${NEMO_CACHE_DIR}"

printf '\n=== Launcher start: %s ===\n' "$(date --iso-8601=seconds)" \
    >> "${log_file}"

python -u prime_parakeet_server.py >> "${log_file}" 2>&1 &
server_pid=$!
printf '%s\n' "${server_pid}" > "${pid_file}"

cleanup() {
    if kill -0 "${server_pid}" 2>/dev/null; then
        kill -TERM "${server_pid}" 2>/dev/null || true
        wait "${server_pid}" 2>/dev/null || true
    fi

    rm -f "${pid_file}"
}

trap cleanup INT TERM EXIT
wait "${server_pid}"
server_status=$?
exit "${server_status}"
