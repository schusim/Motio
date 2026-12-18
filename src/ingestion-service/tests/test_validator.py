"""Tests for MessageValidator against MQTT_API-Specification rules."""

import json
from datetime import timezone
from typing import Any

import pytest
from ingestion.models import MessageValidationError
from ingestion.validator import MessageValidator


def _valid_accel_payload() -> dict[str, Any]:
    return {
        "device_id": "esp32-01",
        "sensor_id": "imu-01",
        "message_counter": 0,
        "boot_counter": 1,
        "timestamp": "2026-11-14T10:15:30.123Z",
        "measurement_type": "acceleration",
        "unit": "m/s^2",
        "value": {"x": 0.12, "y": -0.08, "z": 9.81},
        "angular_velocity": {"x": 0.5, "y": -0.2, "z": 0.0},
    }


def _validator() -> MessageValidator:
    return MessageValidator(expected_device_id="esp32-01", expected_sensor_id="imu-01")


def test_parse_valid_acceleration_measurement() -> None:
    payload = json.dumps(_valid_accel_payload()).encode("utf-8")
    measurement = _validator().parse_measurement(payload)

    assert measurement.device_id == "esp32-01"
    assert measurement.sensor_id == "imu-01"
    assert measurement.boot_counter == 1
    assert measurement.message_counter == 0
    assert measurement.timestamp.tzinfo == timezone.utc
    assert measurement.measurement_type == "acceleration"
    assert measurement.unit == "m/s^2"
    assert measurement.value.z == pytest.approx(9.81)
    assert measurement.angular_velocity is not None
    assert measurement.angular_velocity.x == pytest.approx(0.5)
    assert measurement.reference_id is None


def test_parse_valid_velocity_and_position_without_angular_velocity() -> None:
    vel_payload = {
        "device_id": "esp32-01",
        "sensor_id": "imu-01",
        "message_counter": 1,
        "boot_counter": 1,
        "timestamp": "2026-11-14T10:15:30.223+00:00",
        "measurement_type": "velocity",
        "unit": "m/s",
        "value": {"x": 0.0, "y": 1.5, "z": -0.1},
        "reference_id": "session-001",
    }
    pos_payload = {
        "device_id": "esp32-01",
        "sensor_id": "imu-01",
        "message_counter": 2,
        "boot_counter": 1,
        "timestamp": "2026-11-14T10:15:30.323Z",
        "measurement_type": "position",
        "unit": "m",
        "value": {"x": 1.0, "y": 2.0, "z": 3.0},
        "reference_id": "session-001",
    }

    vel = _validator().parse_measurement(json.dumps(vel_payload))
    pos = _validator().parse_measurement(json.dumps(pos_payload))

    assert vel.angular_velocity is None
    assert vel.reference_id == "session-001"
    assert pos.measurement_type == "position"
    assert pos.unit == "m"


def test_rejects_invalid_json_and_non_finite_values() -> None:
    validator = _validator()

    with pytest.raises(MessageValidationError):
        validator.parse_measurement(b"{invalid json")

    with pytest.raises(MessageValidationError):
        validator.parse_measurement(b"[1, 2, 3]")

    nan_payload = json.dumps(_valid_accel_payload()).replace("9.81", "NaN")
    with pytest.raises(MessageValidationError):
        validator.parse_measurement(nan_payload)

    inf_payload = json.dumps(_valid_accel_payload()).replace("9.81", "Infinity")
    with pytest.raises(MessageValidationError):
        validator.parse_measurement(inf_payload)


def test_rejects_spec_violations_on_measurement() -> None:
    validator = _validator()

    cases: list[dict[str, Any]] = [
        {**_valid_accel_payload(), "device_id": "esp32-02"},
        {**_valid_accel_payload(), "sensor_id": "imu-99"},
        {**_valid_accel_payload(), "boot_counter": 0},
        {**_valid_accel_payload(), "boot_counter": True},
        {**_valid_accel_payload(), "message_counter": -1},
        {**_valid_accel_payload(), "message_counter": False},
        {**_valid_accel_payload(), "unit": "g"},
        {**_valid_accel_payload(), "measurement_type": "temperature"},
        {**_valid_accel_payload(), "timestamp": "2026-11-14T10:15:30"},
        {**_valid_accel_payload(), "timestamp": "2026-11-14T10:15:30+02:00"},
        {**_valid_accel_payload(), "value": {"x": "0.1", "y": 0.0, "z": 0.0}},
        {**_valid_accel_payload(), "value": {"x": True, "y": 0.0, "z": 0.0}},
        {k: v for k, v in _valid_accel_payload().items() if k != "angular_velocity"},
        {
            "device_id": "esp32-01",
            "sensor_id": "imu-01",
            "message_counter": 1,
            "boot_counter": 1,
            "timestamp": "2026-11-14T10:15:30.123Z",
            "measurement_type": "velocity",
            "unit": "m/s",
            "value": {"x": 0.0, "y": 0.0, "z": 0.0},
        },
    ]

    for bad in cases:
        with pytest.raises(MessageValidationError):
            validator.parse_measurement(json.dumps(bad))


def test_parse_sensor_error_with_and_without_timestamp() -> None:
    validator = _validator()

    err_with_ts = validator.parse_error(
        json.dumps(
            {
                "device_id": "esp32-01",
                "sensor_id": "imu-01",
                "message_counter": 1,
                "boot_counter": 1,
                "timestamp": "2026-11-14T10:15:31.123Z",
                "code": "IMU_READ_FAILED",
                "message": "Could not read the IMU.",
            }
        )
    )
    assert err_with_ts.code == "IMU_READ_FAILED"
    assert err_with_ts.timestamp is not None

    err_without_ts = validator.parse_error(
        json.dumps(
            {
                "device_id": "esp32-01",
                "sensor_id": "imu-01",
                "message_counter": 0,
                "boot_counter": 1,
                "code": "IMU_INIT_FAILED",
                "message": "Init failed.",
            }
        )
    )
    assert err_without_ts.timestamp is None

    with pytest.raises(MessageValidationError):
        validator.parse_error(
            json.dumps(
                {
                    "device_id": "esp32-01",
                    "sensor_id": "imu-01",
                    "message_counter": 0,
                    "boot_counter": 1,
                    "code": "UNKNOWN_CODE",
                    "message": "Bad.",
                }
            )
        )


def test_parse_config_ack_ok_and_error() -> None:
    validator = _validator()

    ack_ok = validator.parse_config_ack(
        json.dumps(
            {
                "request_id": "config-001",
                "status": "ok",
                "publish_rate_hz": 10,
                "time_utc": "2026-11-14T10:15:30.001Z",
            }
        )
    )
    assert ack_ok.status == "ok"
    assert ack_ok.publish_rate_hz == 10.0
    assert ack_ok.time_utc is not None

    ack_err = validator.parse_config_ack(
        json.dumps(
            {
                "request_id": "config-002",
                "status": "error",
                "message": "Unsupported publish rate.",
            }
        )
    )
    assert ack_err.status == "error"
    assert ack_err.message == "Unsupported publish rate."

    with pytest.raises(MessageValidationError):
        validator.parse_config_ack(
            json.dumps({"request_id": "config-003", "status": "error"})
        )
