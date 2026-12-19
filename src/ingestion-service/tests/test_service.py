"""End-to-end tests for IngestionService using fake transport and storage."""

import json
from threading import Event

from ingestion.config import IngestionConfig, MqttConfig, StorageConfig, TimingConfig
from ingestion.models import ConfigAck, Measurement, SensorError
from ingestion.service import IngestionService
from ingestion.storage import InMemoryStorage, StorageError


class _FakeTransport:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False
        self.published: list[tuple[str, bytes, int, bool]] = []

    def connect_and_start(self) -> None:
        self.started = True

    def publish(
        self,
        topic: str,
        payload: bytes,
        qos: int = 1,
        retain: bool = False,
    ) -> None:
        self.published.append((topic, payload, qos, retain))

    def stop(self) -> None:
        self.stopped = True


class _FailingStorage(InMemoryStorage):
    def save_measurement(self, measurement: Measurement) -> None:
        raise StorageError("simulated outage")

    def save_error(self, error: SensorError) -> None:
        raise StorageError("simulated outage")

    def save_config_ack(
        self,
        device_id: str,
        sensor_id: str,
        ack: ConfigAck,
    ) -> None:
        raise StorageError("simulated outage")


def _config() -> IngestionConfig:
    return IngestionConfig(
        mqtt=MqttConfig(
            host="mosquitto",
            port=1883,
            topic_prefix="sensors/v1/esp32-01/imu/imu-01",
        ),
        storage=StorageConfig(url="http://postgrest:3000"),
        timing=TimingConfig(sync_time_on_connect=True),
    )


def test_service_end_to_end_flow() -> None:
    storage = InMemoryStorage()
    transport = _FakeTransport()
    service = IngestionService.from_config(
        _config(),
        storage=storage,
        transport=transport,
    )

    service.on_connected()
    assert len(transport.published) == 1
    cfg_topic, cfg_bytes, qos, retain = transport.published[0]
    assert cfg_topic == "sensors/v1/esp32-01/imu/imu-01/config"
    assert qos == 1
    assert retain is False
    cfg_payload = json.loads(cfg_bytes.decode("utf-8"))
    assert "time_utc" in cfg_payload

    meas = json.dumps(
        {
            "device_id": "esp32-01",
            "sensor_id": "imu-01",
            "message_counter": 0,
            "boot_counter": 1,
            "timestamp": "2026-11-14T10:15:30.123Z",
            "measurement_type": "acceleration",
            "unit": "m/s^2",
            "value": {"x": 0.1, "y": 0.2, "z": 9.81},
            "angular_velocity": {"x": 0.0, "y": 0.0, "z": 0.0},
        }
    ).encode("utf-8")

    # Valid + duplicate measurement -> stored only once.
    service.handle_message("sensors/v1/esp32-01/imu/imu-01/measurements", meas)
    service.handle_message("sensors/v1/esp32-01/imu/imu-01/measurements", meas)
    assert len(storage.measurements) == 1

    # Invalid payload does not crash processing.
    service.handle_message(
        "sensors/v1/esp32-01/imu/imu-01/measurements",
        b"{not-valid-json",
    )

    # Error message sharing counter sequence.
    err = json.dumps(
        {
            "device_id": "esp32-01",
            "sensor_id": "imu-01",
            "message_counter": 1,
            "boot_counter": 1,
            "code": "IMU_READ_FAILED",
            "message": "Read failed",
        }
    ).encode("utf-8")
    service.handle_message("sensors/v1/esp32-01/imu/imu-01/errors", err)
    assert len(storage.errors) == 1

    # Config ack is stored once (duplicates ignored).
    ack = json.dumps(
        {
            "request_id": cfg_payload["request_id"],
            "status": "ok",
            "publish_rate_hz": 25,
            "time_utc": "2026-11-14T10:15:30.130Z",
        }
    ).encode("utf-8")
    service.handle_message("sensors/v1/esp32-01/imu/imu-01/config/ack", ack)
    service.handle_message("sensors/v1/esp32-01/imu/imu-01/config/ack", ack)
    assert len(storage.config_acks) == 1

    # Unexpected topic is ignored safely.
    service.handle_message("sensors/v1/other/imu/imu-01/measurements", meas)

    stop_event = Event()
    stop_event.set()
    service.run_forever(stop_event)
    assert transport.started is True
    assert transport.stopped is True


def test_service_survives_storage_errors() -> None:
    transport = _FakeTransport()
    service = IngestionService.from_config(
        _config(),
        storage=_FailingStorage(),
        transport=transport,
    )
    meas = json.dumps(
        {
            "device_id": "esp32-01",
            "sensor_id": "imu-01",
            "message_counter": 0,
            "boot_counter": 1,
            "timestamp": "2026-11-14T10:15:30.123Z",
            "measurement_type": "acceleration",
            "unit": "m/s^2",
            "value": {"x": 0.1, "y": 0.2, "z": 9.81},
            "angular_velocity": {"x": 0.0, "y": 0.0, "z": 0.0},
        }
    ).encode("utf-8")

    # Should handle StorageError without raising out of handle_message.
    service.handle_message("sensors/v1/esp32-01/imu/imu-01/measurements", meas)


def test_time_sync_retries_until_ack_and_resyncs_after_timeout() -> None:
    now = 100.0
    storage = InMemoryStorage()
    transport = _FakeTransport()
    cfg = IngestionConfig(
        mqtt=MqttConfig(
            host="mosquitto",
            port=1883,
            topic_prefix="sensors/v1/esp32-01/imu/imu-01",
        ),
        storage=StorageConfig(url="http://postgrest:3000"),
        timing=TimingConfig(
            sync_time_on_connect=True,
            sync_retry_interval_seconds=5.0,
            stream_timeout_seconds=15.0,
        ),
    )
    service = IngestionService.from_config(
        cfg,
        storage=storage,
        transport=transport,
        monotonic_fn=lambda: now,
    )

    # Before broker connect, check_time_sync does not publish.
    assert service.check_time_sync() is False
    assert len(transport.published) == 0

    # On connect, initial time sync is sent with retain=False.
    service.on_connected()
    assert len(transport.published) == 1
    assert transport.published[0][3] is False

    # While sensor has not acked or sent data, retry publishes a fresh time sync.
    now = 105.0
    assert service.check_time_sync() is True
    assert len(transport.published) == 2

    # Once config/ack with status="ok" arrives, retries pause.
    req_id = json.loads(transport.published[-1][1].decode("utf-8"))["request_id"]
    ack = json.dumps(
        {
            "request_id": req_id,
            "status": "ok",
            "publish_rate_hz": None,
            "time_utc": "2026-12-19T16:00:00.000Z",
        }
    ).encode("utf-8")
    service.handle_message("sensors/v1/esp32-01/imu/imu-01/config/ack", ack)

    now = 110.0
    assert service.check_time_sync() is False
    assert len(transport.published) == 2

    # After stream_timeout_seconds of silence (e.g. sensor restart), re-sync triggers.
    now = 120.0
    assert service.check_time_sync() is True
    assert len(transport.published) == 3
    assert transport.published[-1][3] is False
