"""CLI entrypoint for the MQTT ingestion service."""

import os
from pathlib import Path
from threading import Event

from ingestion.config import ConfigLoader
from ingestion.service import IngestionService


def _resolve_config_path() -> Path:
    """Resolve the path to the configuration file.

    Checks the INGESTION_CONFIG environment variable first.
    Falls back to the default config.ini location.
    """
    env_path = os.environ.get("INGESTION_CONFIG")
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parents[1] / "config" / "config.ini"


def main() -> None:
    """Load configuration and run ingestion."""
    config = ConfigLoader.load(_resolve_config_path())
    service = IngestionService.from_config(config)

    try:
        service.run_forever(Event())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
