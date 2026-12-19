"""Tests for PostgrestStorage and InMemoryStorage."""

from datetime import datetime, timezone
from typing import Any

import pytest
import requests
from ingestion.config import StorageConfig
from ingestion.models import ConfigAck, Measurement, SensorError, Vector3D
from ingestion.storage import InMemoryStorage, PostgrestStorage, StorageError


class _FakeResponse:
    def __init__(
        self,
        status_code: int = 201,
        text: str = "",
        json_data: Any = None,
    ) -> None:
        self.status_code = status_code
        self.text = text
        self._json_data = [] if json_data is None else json_data

    def json(self) -> Any:
        return self._json_data


class _FakeSession:
    def __init__(
        self,
        post_response: _FakeResponse | None = None,
        get_response: _FakeResponse | None = None,
        exc: Exception | None = None,
    ) -> None:
        self.headers: dict[str, str] = {}
        self.get_calls: list[dict[str, Any]] = []
        self.post_calls: list[dict[str, Any]] = []
        self._post_response = post_response or _FakeResponse(status_code=201)
        self._get_response = get_response or _FakeResponse(
            status_code=200, json_data=[]
        )
        self._exc = exc
        self.closed = False

    def get(
        self,
        url: str,
        params: dict[str, str],
        timeout: float,
    ) -> _FakeResponse:
        self.get_calls.append({"url": url, "params": params, "timeout": timeout})
        if self._exc is not None:
            raise self._exc
        return self._get_response

    def post(self, url: str, json: dict[str, Any], timeout: float) -> _FakeResponse:
        self.post_calls.append({"url": url, "json": json, "timeout": timeout})
        if self._exc is not None:
            raise self._exc
        return self._post_response

    def close(self) -> None:
        self.closed = True


def test_postgrest_storage_registers_sensor_and_posts_schema_payloads() -> None:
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
    storage.save_measurement(
        Measurement(
            device_id="esp32-01",
            sensor_id="imu-01",
            boot_counter=1,
            message_counter=1,
            timestamp=ts,
            measurement_type="acceleration",
            unit="m/s^2",
            value=Vector3D(0.13, -0.07, 9.80),
            angular_velocity=Vector3D(0.4, -0.1, 0.0),
        )
    )
    storage.save_error(
        SensorError(
            device_id="esp32-01",
            sensor_id="imu-01",
            boot_counter=1,
            message_counter=2,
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

    assert [call["url"] for call in session.post_calls] == [
        "http://postgrest:3000/device",
        "http://postgrest:3000/sensor",
        "http://postgrest:3000/measurement",
        "http://postgrest:3000/measurement",
        "http://postgrest:3000/error",
        "http://postgrest:3000/config",
    ]
    assert session.post_calls[0]["json"] == {"device_id": 1, "device_name": "esp32-01"}
    assert session.post_calls[1]["json"] == {
        "device_id": 1,
        "sensor_id": 1,
        "sensor_name": "imu-01",
    }
    assert session.post_calls[2]["json"]["device_id"] == 1
    assert session.post_calls[2]["json"]["sensor_id"] == 1
    assert session.post_calls[2]["json"]["measurement_id"] == 1
    assert session.post_calls[2]["json"]["data"]["value"]["z"] == 9.81
    assert session.post_calls[3]["json"]["measurement_id"] == 2
    assert session.post_calls[4]["json"] == {
        "device_id": 1,
        "sensor_id": 1,
        "error_id": 1,
        "timestamp": None,
        "measurement_type": None,
        "boot_counter": 1,
        "message_counter": 2,
        "data": {
            "code": "IMU_READ_FAILED",
            "message": "Could not read the IMU.",
        },
    }
    assert session.post_calls[5]["json"] == {
        "device_id": 1,
        "sensor_id": 1,
        "config_id": 1,
        "timestamp": "2026-11-14T10:15:30.123Z",
        "refresh_rate": 10,
    }


def test_postgrest_storage_raises_storage_error_on_failure() -> None:
    bad_http = _FakeSession(
        post_response=_FakeResponse(status_code=500, text="db down"),
    )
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
