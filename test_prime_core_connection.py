"""Non-destructive connection test for a running PRIME Core service."""

from __future__ import annotations

import argparse
from pathlib import Path

from prime_core.client import PrimeCoreClient
from prime_core.config import DEFAULT_DEVICE_ID, default_config_path


PROJECT_ROOT = Path(__file__).resolve().parent


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--command",
        default="What time is it?",
        help="Use an information-only command for the first test.",
    )
    parser.add_argument("--device", default=DEFAULT_DEVICE_ID)
    parser.add_argument("--config", type=Path)
    return parser.parse_args()


def main() -> int:
    arguments = parse_arguments()
    config_path = (
        arguments.config.resolve()
        if arguments.config
        else default_config_path(PROJECT_ROOT)
    )
    client = PrimeCoreClient.from_config(
        config_path=config_path,
        project_root=PROJECT_ROOT,
        device_id=arguments.device,
    )

    print("=== PRIME Core Connection Test ===")
    health = client.health()
    print("Health:", health["status"])
    print("Version:", health["version"])

    capabilities = client.capabilities()["capabilities"]
    print("Capabilities:", len(capabilities))

    result = client.execute(arguments.command)
    print("Intent:", result["intent"])
    print("Permission:", result["permission"])
    print("Handled:", result["handled"])
    print("Success:", result["success"])
    print("Response:", result["response"])
    print("Replayed:", result["replayed"])
    print()

    if health.get("status") != "ready":
        raise RuntimeError("PRIME Core is not ready.")

    if not result.get("success"):
        raise RuntimeError("The information-only command was not successful.")

    print("PRIME CORE CONNECTION TEST PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

