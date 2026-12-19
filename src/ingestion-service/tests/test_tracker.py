"""Tests for StreamTracker duplicate detection."""

from datetime import datetime, timezone

from ingestion.models import Measurement, SensorError, Vector3D
from ingestion.tracker import StreamTracker


def _measurement(boot_counter: int, message_counter: int) -> Measurement:
    return Measurement(
        device_id="esp32-01",
        sensor_id="imu-01",
        boot_counter=boot_counter,
        message_counter=message_counter,
        timestamp=datetime(2026, 11, 14, 10, 15, 30, tzinfo=timezone.utc),
        measurement_type="acceleration",
        unit="m/s^2",
        value=Vector3D(0.0, 0.0, 9.81),
        angular_velocity=Vector3D(0.0, 0.0, 0.0),
    )


def _sensor_error(boot_counter: int, message_counter: int) -> SensorError:
    return SensorError(
        device_id="esp32-01",
        sensor_id="imu-01",
        boot_counter=boot_counter,
        message_counter=message_counter,
        code="IMU_READ_FAILED",
        message="Read failed",
    )


def test_shared_counter_and_duplicate_detection() -> None:
    tracker = StreamTracker()

    assert tracker.is_duplicate_measurement(_measurement(1, 0)) is False
    assert tracker.is_duplicate_error(_sensor_error(1, 1)) is False
    assert tracker.is_duplicate_measurement(_measurement(1, 2)) is False

    assert tracker.is_duplicate_measurement(_measurement(1, 2)) is True
    assert tracker.is_duplicate_error(_sensor_error(1, 1)) is True
    assert tracker.is_duplicate_measurement(_measurement(2, 0)) is False
