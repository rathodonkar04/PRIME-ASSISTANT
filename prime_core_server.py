"""Start PRIME Core v1 on the local Windows loopback interface."""

from __future__ import annotations

import argparse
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

    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nStopping PRIME Core...")
    finally:
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

