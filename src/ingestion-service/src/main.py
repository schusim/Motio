"""CLI entrypoint for the MQTT ingestion service."""

import logging
import os
from pathlib import Path
from threading import Event

from ingestion.config import ConfigLoader
from ingestion.service import IngestionService

logger = logging.getLogger(__name__)


def _configure_logging() -> None:
    """Configure basic stdout logging for the ingestion service."""
    level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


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
    _configure_logging()
    config_path = _resolve_config_path()
    config = ConfigLoader.load(config_path)
    logger.info(
        "Starting ingestion service (config=%s, broker=%s:%d, prefix=%s, storage=%s)",
        config_path,
        config.mqtt.host,
        config.mqtt.port,
        config.mqtt.topic_prefix,
        config.storage.url,
    )
    service = IngestionService.from_config(config)

    try:
        service.run_forever(Event())
    except KeyboardInterrupt:
        logger.info("Shutting down ingestion service.")


if __name__ == "__main__":
    main()
