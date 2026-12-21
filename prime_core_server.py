"""Start PRIME Core v1 on the local Windows loopback interface."""

from __future__ import annotations

import argparse
import os
import threading
from pathlib import Path

from command_executor import PrimeCommandExecutor
from prime_core.audit import AuditLog
from prime_core.config import default_config_path, load_core_config
from prime_core.http_server import build_http_server
from prime_core.service import PrimeCoreService


PROJECT_ROOT = Path(__file__).resolve().parent


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    return parser.parse_args()


def main() -> int:
    arguments = parse_arguments()
    config_path = (
        arguments.config.resolve()
        if arguments.config
        else default_config_path(PROJECT_ROOT)
    )
    config = load_core_config(config_path, PROJECT_ROOT)
    runtime = PROJECT_ROOT / "data" / "prime_runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    # Lock before constructing DesktopEngine, which performs restart recovery.
    import msvcrt
    lock = (runtime / "core.lock").open("a+b")
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    # Windows venv launchers can have a wrapper PID distinct from the interpreter.
    stops = [runtime / f"stop-core-{pid}" for pid in (os.getpid(), os.getppid())]
    for stop in stops:
        stop.unlink(missing_ok=True)
    audit_log = AuditLog(config.audit_path)
    executor = PrimeCommandExecutor()
    service = PrimeCoreService(executor, audit_log)
    server = build_http_server(service=service, config=config)

    print("=== PRIME Core v1 ===")
    print("Configuration:", config.config_path)
    print("Registered devices:", ", ".join(sorted(config.devices)))
    print("Audit chain: verified")
    print("Capabilities:", len(service.capabilities()))
    print("Listening:", config.service_url)
    print("Health: /health")
    print("Commands: /v1/commands")
    print("Press Ctrl+C to stop.")
    print()

    finished = threading.Event()
    def watch_stop():
        while not finished.wait(0.25):
            if any(path.exists() for path in stops):
                server.shutdown()
                return

    threading.Thread(target=watch_stop, daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nStopping PRIME Core...")
    finally:
        finished.set()
        server.server_close()
        executor.close()
        for stop in stops:
            stop.unlink(missing_ok=True)
        lock.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

