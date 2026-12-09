"""thou shalt write tests - William Shakespeare"""

from device_simulator.messages import (
    ack_message_error,
    ack_message_success,
    measurement_message_imu,
    timestamp,
)


def test_timestamp_format():
    ts = timestamp()
    assert list(ts)[-1] == ("Z")
    assert len(ts) == 24


def test_message_contains_given_values():
    acc = {"x": 0.12, "y": -0.08, "z": 9.81}
    gyro = {"x": 0.50, "y": -0.20, "z": 0.00}
    msg = measurement_message_imu(
        "esp32-01", "imu-01", 3, "2026-12-06T10:00:00.000Z", 7, acc, gyro
    )
    assert msg["unit"] == "m/s^2"
    assert msg["device_id"] == "esp32-01"
    assert msg["sensor_id"] == "imu-01"
    assert msg["boot_counter"] == 3
    assert msg["message_counter"] == 7
    assert msg["timestamp"] == "2026-12-06T10:00:00.000Z"
    assert msg["value"] == acc
    assert msg["angular_velocity"] == gyro


def test_acknowledge_message_success():
    ack_success = ack_message_success("001", 10)
    assert ack_success["request_id"] == "001"
    assert ack_success["publish_rate_hz"] == 10
    assert len(ack_success["time_utc"]) == 24


def test_acknowledge_message_error():
    ack_error = ack_message_error("004", "im tired :( ")
    assert ack_error["request_id"] == "004"
    assert ack_error["status"] == "error"
