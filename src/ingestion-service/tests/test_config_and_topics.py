"""Tests for TopicSet and ConfigLoader."""

from pathlib import Path

import pytest
from ingestion.config import ConfigLoader
from ingestion.topics import TopicSet


def test_topic_set_from_valid_prefix() -> None:
    topics = TopicSet.from_prefix("sensors/v1/esp32-01/imu/imu-01/")

    assert topics.prefix == "sensors/v1/esp32-01/imu/imu-01"
    assert topics.device_id == "esp32-01"
    assert topics.sensor_type == "imu"
    assert topics.sensor_id == "imu-01"
    assert topics.measurements == "sensors/v1/esp32-01/imu/imu-01/measurements"
    assert topics.errors == "sensors/v1/esp32-01/imu/imu-01/errors"
    assert topics.config == "sensors/v1/esp32-01/imu/imu-01/config"
    assert topics.config_ack == "sensors/v1/esp32-01/imu/imu-01/config/ack"
    assert topics.subscribe_topics == (
        topics.measurements,
        topics.errors,
        topics.config_ack,
    )


@pytest.mark.parametrize(
    "bad_prefix",
    [
        "",
        "sensors/v2/esp32-01/imu/imu-01",
        "sensors/v1/esp32-01/imu",
        "sensors/v1/esp32-01//imu-01",
        "other/v1/esp32-01/imu/imu-01",
    ],
)
def test_topic_set_rejects_invalid_prefixes(bad_prefix: str) -> None:
    with pytest.raises(ValueError):
        TopicSet.from_prefix(bad_prefix)


def test_config_loader_full_ini_and_env_secrets(tmp_path: Path) -> None:
    ini_file = tmp_path / "config.ini"
    ini_file.write_text(
        "[mqtt]\n"
        "host = mosquitto\n"
        "port = 1883\n"
        "topic_prefix = sensors/v1/esp32-01/imu/imu-01\n"
        "keepalive_seconds = 45\n"
        "reconnect_min_delay = 2\n"
        "reconnect_max_delay = 60\n\n"
        "[storage]\n"
        "url = http://postgrest:3000/\n"
        "timeout_seconds = 3.5\n"
        "measurements_endpoint = measurements\n"
        "errors_endpoint = errors\n"
        "configs_endpoint = configs\n\n"
        "[timing]\n"
        "sync_time_on_connect = false\n"
        "sync_retry_interval_seconds = 2.5\n"
        "stream_timeout_seconds = 30\n",
        encoding="utf-8",
    )

    config = ConfigLoader.load(
        ini_file,
        env={
            "MQTT_USERNAME": "sensor-user",
            "MQTT_PASSWORD": "secret",
            "POSTGREST_AUTH_TOKEN": "jwt-token",
        },
    )

    assert config.mqtt.host == "mosquitto"
    assert config.mqtt.port == 1883
    assert config.mqtt.keepalive_seconds == 45
    assert config.mqtt.reconnect_min_delay == 2
    assert config.mqtt.reconnect_max_delay == 60
    assert config.mqtt.username == "sensor-user"
    assert config.mqtt.password == "secret"

    assert config.storage.url == "http://postgrest:3000"
    assert config.storage.timeout_seconds == 3.5
    assert config.storage.measurements_endpoint == "measurements"
    assert config.storage.errors_endpoint == "errors"
    assert config.storage.configs_endpoint == "configs"
    assert config.storage.auth_token == "jwt-token"

    assert config.timing.sync_time_on_connect is False
    assert config.timing.sync_retry_interval_seconds == 2.5
    assert config.timing.stream_timeout_seconds == 30.0


def test_config_loader_defaults_and_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        ConfigLoader.load(tmp_path / "missing.ini", env={})

    ini_file = tmp_path / "minimal.ini"
    ini_file.write_text(
        "[mqtt]\n"
        "host = localhost\n"
        "port = 1883\n"
        "topic_prefix = sensors/v1/esp32-01/imu/imu-01\n\n"
        "[storage]\n"
        "url = http://localhost:3000\n",
        encoding="utf-8",
    )

    config = ConfigLoader.load(ini_file, env={"STORAGE_AUTH_TOKEN": "alt-token"})
    assert config.timing.sync_time_on_connect is True
    assert config.timing.sync_retry_interval_seconds == 5.0
    assert config.timing.stream_timeout_seconds == 15.0
    assert config.storage.auth_token == "alt-token"


def test_config_loader_rejects_invalid_values(tmp_path: Path) -> None:
    ini_file = tmp_path / "bad.ini"
    ini_file.write_text(
        "[mqtt]\n"
        "host = localhost\n"
        "port = 0\n"
        "topic_prefix = sensors/v1/esp32-01/imu/imu-01\n\n"
        "[storage]\n"
        "url = http://localhost:3000\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        ConfigLoader.load(ini_file, env={})
