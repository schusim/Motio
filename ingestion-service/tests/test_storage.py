"""Tests for PostgrestStorage and InMemoryStorage."""

from datetime import datetime, timezone
from typing import Any

import pytest
import requests
from ingestion.config import StorageConfig
from ingestion.models import ConfigAck, Measurement, SensorError, Vector3D
from ingestion.storage import InMemoryStorage, PostgrestStorage, StorageError


class _FakeResponse:
    def __init__(self, status_code: int = 201, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


class _FakeSession:
    def __init__(
        self,
        response: _FakeResponse | None = None,
        exc: Exception | None = None,
    ) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[dict[str, Any]] = []
        self._response = response or _FakeResponse()
        self._exc = exc
        self.closed = False

    def post(self, url: str, json: dict[str, Any], timeout: float) -> _FakeResponse:
        self.calls.append({"url": url, "json": json, "timeout": timeout})
        if self._exc is not None:
            raise self._exc
        return self._response

    def close(self) -> None:
        self.closed = True


def test_postgrest_storage_posts_expected_payloads() -> None:
    session = _FakeSession()
    cfg = StorageConfig(
        url="http://postgrest:3000",
        timeout_seconds=4.0,
        auth_token="secret-jwt",
    )
    storage = PostgrestStorage(cfg, session=session)  # type: ignore[arg-type]

    assert session.headers["Authorization"] == "Bearer secret-jwt"
    assert session.headers["Prefer"] == "return=minimal"

    ts = datetime(2026, 11, 14, 10, 15, 30, 123000, tzinfo=timezone.utc)
    storage.save_measurement(
        Measurement(
            device_id="esp32-01",
            sensor_id="imu-01",
            boot_counter=1,
            message_counter=0,
            timestamp=ts,
            measurement_type="acceleration",
            unit="m/s^2",
            value=Vector3D(0.12, -0.08, 9.81),
            angular_velocity=Vector3D(0.5, -0.2, 0.0),
        )
    )
    storage.save_error(
        SensorError(
            device_id="esp32-01",
            sensor_id="imu-01",
            boot_counter=1,
            message_counter=1,
            code="IMU_READ_FAILED",
            message="Could not read the IMU.",
            timestamp=None,
        )
    )
    storage.save_config_ack(
        "esp32-01",
        "imu-01",
        ConfigAck(
            request_id="config-001",
            status="ok",
            publish_rate_hz=10.0,
            time_utc=ts,
        ),
    )

    assert len(session.calls) == 3
    assert session.calls[0]["url"] == "http://postgrest:3000/measurement"
    assert session.calls[0]["json"]["data"]["value"]["z"] == 9.81
    assert session.calls[1]["url"] == "http://postgrest:3000/error"
    assert session.calls[1]["json"]["timestamp"] is None
    assert session.calls[2]["url"] == "http://postgrest:3000/config"
    assert session.calls[2]["json"]["request_id"] == "config-001"


def test_postgrest_storage_raises_storage_error_on_failure() -> None:
    bad_http = _FakeSession(response=_FakeResponse(status_code=500, text="db down"))
    storage_http = PostgrestStorage(
        StorageConfig(url="http://postgrest:3000"),
        session=bad_http,  # type: ignore[arg-type]
    )
    with pytest.raises(StorageError):
        storage_http.save_error(
            SensorError("esp32-01", "imu-01", 1, 0, "IMU_INIT_FAILED", "fail")
        )

    net_fail = _FakeSession(exc=requests.ConnectionError("refused"))
    storage_net = PostgrestStorage(
        StorageConfig(url="http://postgrest:3000"),
        session=net_fail,  # type: ignore[arg-type]
    )
    with pytest.raises(StorageError):
        storage_net.save_error(
            SensorError("esp32-01", "imu-01", 1, 0, "IMU_INIT_FAILED", "fail")
        )


def test_in_memory_storage_records_all_types() -> None:
    store = InMemoryStorage()
    ts = datetime(2026, 11, 14, 10, 15, 30, tzinfo=timezone.utc)
    store.save_measurement(
        Measurement(
            device_id="esp32-01",
            sensor_id="imu-01",
            boot_counter=1,
            message_counter=0,
            timestamp=ts,
            measurement_type="velocity",
            unit="m/s",
            value=Vector3D(0.0, 0.0, 0.0),
            reference_id="session-001",
        )
    )
    store.save_error(
        SensorError("esp32-01", "imu-01", 1, 1, "IMU_DISCONNECTED", "lost")
    )
    store.save_config_ack("esp32-01", "imu-01", ConfigAck("cfg-1", "ok"))
    store.close()

    assert len(store.measurements) == 1
    assert len(store.errors) == 1
    assert len(store.config_acks) == 1
