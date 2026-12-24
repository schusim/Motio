"""Configuration loading from INI files and environment variables."""

import os
from collections.abc import Mapping
from configparser import ConfigParser
from dataclasses import dataclass
from pathlib import Path

from ingestion.topics import TopicSet


@dataclass(frozen=True)
class MqttConfig:
    """MQTT broker connection settings."""

    host: str
    port: int
    topic_prefix: str
    keepalive_seconds: int = 30
    reconnect_min_delay: int = 1
    reconnect_max_delay: int = 30
    username: str | None = None
    password: str | None = None


@dataclass(frozen=True)
class StorageConfig:
    """PostgREST storage endpoint settings."""

    url: str
    timeout_seconds: float = 5.0
    devices_endpoint: str = "device"
    sensors_endpoint: str = "sensor"
    measurements_endpoint: str = "measurement"
    errors_endpoint: str = "error"
    configs_endpoint: str = "config"
    auth_token: str | None = None


@dataclass(frozen=True)
class TimingConfig:
    """Sensor time synchronization settings."""

    sync_time_on_connect: bool = True
    sync_retry_interval_seconds: float = 5.0
    stream_timeout_seconds: float = 15.0


@dataclass(frozen=True)
class IngestionConfig:
    """Top-level ingestion service configuration."""

    mqtt: MqttConfig
    storage: StorageConfig
    timing: TimingConfig


class ConfigLoader:
    """Loads IngestionConfig from config.ini and environment secrets."""

    @classmethod
    def load(
        cls,
        config_path: Path,
        env: Mapping[str, str] | None = None,
    ) -> IngestionConfig:
        """Read and validate INI configuration plus environment secrets."""
        parser = ConfigParser()
        if not parser.read(config_path, encoding="utf-8"):
            raise FileNotFoundError(f"Configuration file not found: {config_path}")

        environ = os.environ if env is None else env

        mqtt = cls._load_mqtt(parser, environ)
        storage = cls._load_storage(parser, environ)
        timing = cls._load_timing(parser)

        return IngestionConfig(
            mqtt=mqtt,
            storage=storage,
            timing=timing,
        )

    @staticmethod
    def _load_mqtt(parser: ConfigParser, env: Mapping[str, str]) -> MqttConfig:
        host = parser.get("mqtt", "host").strip()
        if not host:
            raise ValueError("mqtt.host must not be empty.")
        port = parser.getint("mqtt", "port")
        if port <= 0 or port > 65535:
            raise ValueError(f"mqtt.port must be between 1 and 65535, got {port}.")

        topic_prefix = parser.get("mqtt", "topic_prefix").strip()
        topics = TopicSet.from_prefix(topic_prefix)

        keepalive = parser.getint("mqtt", "keepalive_seconds", fallback=30)
        reconnect_min = parser.getint("mqtt", "reconnect_min_delay", fallback=1)
        reconnect_max = parser.getint("mqtt", "reconnect_max_delay", fallback=30)
        if keepalive <= 0 or reconnect_min <= 0 or reconnect_max < reconnect_min:
            raise ValueError("Invalid MQTT keepalive or reconnect delay settings.")

        return MqttConfig(
            host=host,
            port=port,
            topic_prefix=topics.prefix,
            keepalive_seconds=keepalive,
            reconnect_min_delay=reconnect_min,
            reconnect_max_delay=reconnect_max,
            username=env.get("MQTT_USERNAME") or None,
            password=env.get("MQTT_PASSWORD") or None,
        )

    @staticmethod
    def _load_storage(parser: ConfigParser, env: Mapping[str, str]) -> StorageConfig:
        url = parser.get("storage", "url").strip().rstrip("/")
        if not url:
            raise ValueError("storage.url must not be empty.")
        timeout_seconds = parser.getfloat("storage", "timeout_seconds", fallback=5.0)
        if timeout_seconds <= 0:
            raise ValueError("storage.timeout_seconds must be positive.")

        auth_token = (
            env.get("POSTGREST_AUTH_TOKEN") or env.get("STORAGE_AUTH_TOKEN") or None
        )
        return StorageConfig(
            url=url,
            timeout_seconds=timeout_seconds,
            devices_endpoint=parser.get(
                "storage", "devices_endpoint", fallback="device"
            )
            .strip()
            .lstrip("/"),
            sensors_endpoint=parser.get(
                "storage", "sensors_endpoint", fallback="sensor"
            )
            .strip()
            .lstrip("/"),
            measurements_endpoint=parser.get(
                "storage",
                "measurements_endpoint",
                fallback="measurement",
            )
            .strip()
            .lstrip("/"),
            errors_endpoint=parser.get("storage", "errors_endpoint", fallback="error")
            .strip()
            .lstrip("/"),
            configs_endpoint=parser.get(
                "storage", "configs_endpoint", fallback="config"
            )
            .strip()
            .lstrip("/"),
            auth_token=auth_token,
        )

    @staticmethod
    def _load_timing(parser: ConfigParser) -> TimingConfig:
        sync_on_connect = parser.getboolean(
            "timing",
            "sync_time_on_connect",
            fallback=True,
        )
        sync_retry_interval = parser.getfloat(
            "timing",
            "sync_retry_interval_seconds",
            fallback=5.0,
        )
        stream_timeout = parser.getfloat(
            "timing",
            "stream_timeout_seconds",
            fallback=15.0,
        )
        if sync_retry_interval < 0:
            raise ValueError("timing.sync_retry_interval_seconds must be non-negative.")
        if stream_timeout < 0:
            raise ValueError("timing.stream_timeout_seconds must be non-negative.")
        return TimingConfig(
            sync_time_on_connect=sync_on_connect,
            sync_retry_interval_seconds=sync_retry_interval,
            stream_timeout_seconds=stream_timeout,
        )
