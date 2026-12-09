"""Message envelope and timestamp formatting"""

from datetime import UTC, datetime


# create timestamp
def timestamp():
    now = datetime.now(UTC)
    timestamp = str(now.isoformat(timespec="milliseconds") + "Z")
    timestamp = timestamp[:-7] + "Z"
    return timestamp


def measurement_message_imu(
    device_id,
    sensor_id,
    boot_counter,
    timestamp,
    message_counter,
    acceleration,
    angular_velocity,
):
    message = {
        "device_id": device_id,
        "sensor_id": sensor_id,
        "message_counter": message_counter,
        "boot_counter": boot_counter,
        "timestamp": timestamp,
        "measurement_type": "acceleration",
        "unit": "m/s^2",
        "value": acceleration,
        "angular_velocity": angular_velocity,
    }
    return message


def ack_message_success(request_id, publish_rate_hz):
    return {
        "request_id": request_id,
        "status": "ok",
        "publish_rate_hz": publish_rate_hz,
        "time_utc": timestamp(),
    }


def ack_message_error(request_id, message):
    return {"request_id": request_id, "status": "error", "message": message}


# TODO: write sensor read error message... maybe later
