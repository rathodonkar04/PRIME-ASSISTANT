"""One-time safe configuration creator for PRIME Core v1."""

from __future__ import annotations

import argparse
from pathlib import Path

from prime_core.config import (
    DEFAULT_DEVICE_ID,
    create_default_config,
    default_config_path,
    load_core_config,
)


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

    print("=== PRIME Core v1 Setup ===")
    print("Project:", PROJECT_ROOT)
    print("Configuration:", config_path)
    print()

    if config_path.exists():
        print("Existing configuration found; it was not overwritten.")
    else:
        create_default_config(config_path, PROJECT_ROOT)
        print("New authenticated configuration created.")

    config = load_core_config(config_path, PROJECT_ROOT)

    print("Bind:", config.bind)
    print("Port:", config.port)
    print("Service URL:", config.service_url)
    print("Registered devices:", ", ".join(sorted(config.devices)))
    print("Default client:", DEFAULT_DEVICE_ID)
    print("Audit log:", config.audit_path)
    print()
    print("PRIME CORE SETUP PASSED")
    print("Authentication tokens were intentionally not printed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

