"""Payload parsing and strict validation against MQTT_API-Specification."""

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, NoReturn, cast

from ingestion.models import (
    ConfigAck,
    Measurement,
    MessageValidationError,
    SensorError,
    Vector3D,
)

MEASUREMENT_UNITS: dict[str, str] = {
    "acceleration": "m/s^2",
    "velocity": "m/s",
    "position": "m",
}

VALID_ERROR_CODES: frozenset[str] = frozenset(
    {
        "IMU_INIT_FAILED",
        "IMU_READ_FAILED",
        "IMU_DISCONNECTED",
    }
)


def _reject_non_finite_constant(constant: str) -> NoReturn:
    raise MessageValidationError(
        f"Non-finite JSON numeric constant is not allowed: {constant}"
    )


class MessageValidator:
    """Validates and parses UTF-8 JSON payloads for one configured sensor."""

    def __init__(self, expected_device_id: str, expected_sensor_id: str) -> None:
        self._expected_device_id = expected_device_id
        self._expected_sensor_id = expected_sensor_id

    def parse_measurement(self, payload: bytes | str) -> Measurement:
        """Parse and validate a payload from the measurements topic."""
        data = self._decode_json_object(payload)
        device_id, sensor_id = self._validate_ids(data)
        boot_counter, message_counter = self._validate_counters(data)
        timestamp = self._parse_utc_timestamp(
            data.get("timestamp"),
            field_name="timestamp",
        )

        raw_type = data.get("measurement_type")
        if not isinstance(raw_type, str) or raw_type not in MEASUREMENT_UNITS:
            raise MessageValidationError(f"Unsupported measurement_type: {raw_type!r}")
        measurement_type = cast(
            Literal["acceleration", "velocity", "position"],
            raw_type,
        )

        unit = data.get("unit")
        expected_unit = MEASUREMENT_UNITS[measurement_type]
        if not isinstance(unit, str) or unit != expected_unit:
            raise MessageValidationError(
                f"Unit mismatch for {measurement_type}: "
                f"expected {expected_unit!r}, got {unit!r}"
            )

        value = self._parse_vector3d(data.get("value"), field_name="value")
        angular_velocity = self._parse_optional_vector3d(
            data.get("angular_velocity"),
            field_name="angular_velocity",
        )
        if measurement_type == "acceleration" and angular_velocity is None:
            raise MessageValidationError(
                "angular_velocity is required for acceleration measurements."
            )

        reference_id = self._parse_optional_non_empty_str(
            data.get("reference_id"),
            field_name="reference_id",
        )
        if measurement_type in ("velocity", "position") and reference_id is None:
            raise MessageValidationError(
                f"reference_id is required for {measurement_type} measurements."
            )

        return Measurement(
            device_id=device_id,
            sensor_id=sensor_id,
            boot_counter=boot_counter,
            message_counter=message_counter,
            timestamp=timestamp,
            measurement_type=measurement_type,
            unit=unit,
            value=value,
            angular_velocity=angular_velocity,
            reference_id=reference_id,
        )

    def parse_error(self, payload: bytes | str) -> SensorError:
        """Parse and validate a payload from the errors topic."""
        data = self._decode_json_object(payload)
        device_id, sensor_id = self._validate_ids(data)
        boot_counter, message_counter = self._validate_counters(data)

        raw_timestamp = data.get("timestamp")
        timestamp = (
            None
            if raw_timestamp is None
            else self._parse_utc_timestamp(raw_timestamp, field_name="timestamp")
        )

        code = data.get("code")
        if not isinstance(code, str) or code not in VALID_ERROR_CODES:
            raise MessageValidationError(f"Invalid sensor error code: {code!r}")

        message = self._require_non_empty_str(data.get("message"), "message")

        return SensorError(
            device_id=device_id,
            sensor_id=sensor_id,
            boot_counter=boot_counter,
            message_counter=message_counter,
            code=code,
            message=message,
            timestamp=timestamp,
        )

    def parse_config_ack(self, payload: bytes | str) -> ConfigAck:
        """Parse and validate a payload from the config/ack topic."""
        data = self._decode_json_object(payload)
        request_id = self._require_non_empty_str(
            data.get("request_id"),
            "request_id",
        )

        raw_status = data.get("status")
        if raw_status not in ("ok", "error"):
            raise MessageValidationError(f"Invalid config ack status: {raw_status!r}")
        status = cast(Literal["ok", "error"], raw_status)

        publish_rate_hz: float | None = None
        if data.get("publish_rate_hz") is not None:
            publish_rate_hz = self._parse_finite_float(
                data["publish_rate_hz"],
                field_name="publish_rate_hz",
            )
            if publish_rate_hz <= 0:
                raise MessageValidationError("publish_rate_hz must be positive.")

        time_utc: datetime | None = None
        if data.get("time_utc") is not None:
            time_utc = self._parse_utc_timestamp(
                data["time_utc"],
                field_name="time_utc",
            )

        raw_message = data.get("message")
        message: str | None = None
        if status == "error":
            message = self._require_non_empty_str(raw_message, "message")
        elif raw_message is not None:
            if not isinstance(raw_message, str):
                raise MessageValidationError("message must be a string.")
            message = raw_message

        return ConfigAck(
            request_id=request_id,
            status=status,
            publish_rate_hz=publish_rate_hz,
            time_utc=time_utc,
            message=message,
        )

    def _decode_json_object(self, payload: bytes | str) -> dict[str, Any]:
        if isinstance(payload, bytes):
            try:
                text = payload.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise MessageValidationError("Payload is not valid UTF-8.") from exc
        else:
            text = payload

        try:
            parsed = json.loads(text, parse_constant=_reject_non_finite_constant)
        except json.JSONDecodeError as exc:
            raise MessageValidationError(f"Invalid JSON payload: {exc}") from exc

        if not isinstance(parsed, dict):
            raise MessageValidationError("JSON payload root must be an object.")
        return parsed

    def _validate_ids(self, data: dict[str, Any]) -> tuple[str, str]:
        device_id = data.get("device_id")
        sensor_id = data.get("sensor_id")
        if device_id != self._expected_device_id:
            raise MessageValidationError(
                f"device_id mismatch: expected {self._expected_device_id!r}, "
                f"got {device_id!r}"
            )
        if sensor_id != self._expected_sensor_id:
            raise MessageValidationError(
                f"sensor_id mismatch: expected {self._expected_sensor_id!r}, "
                f"got {sensor_id!r}"
            )
        return str(device_id), str(sensor_id)

    def _validate_counters(self, data: dict[str, Any]) -> tuple[int, int]:
        boot_counter = self._parse_int(data.get("boot_counter"), "boot_counter")
        if boot_counter < 1:
            raise MessageValidationError(
                f"boot_counter must be >= 1, got {boot_counter}"
            )
        message_counter = self._parse_int(
            data.get("message_counter"),
            "message_counter",
        )
        if message_counter < 0:
            raise MessageValidationError(
                f"message_counter must be >= 0, got {message_counter}"
            )
        return boot_counter, message_counter

    @staticmethod
    def _parse_int(value: Any, field_name: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise MessageValidationError(
                f"{field_name} must be an integer, got {value!r}"
            )
        return value

    @staticmethod
    def _parse_finite_float(value: Any, field_name: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise MessageValidationError(f"{field_name} must be numeric, got {value!r}")
        number = float(value)
        if not math.isfinite(number):
            raise MessageValidationError(f"{field_name} must be finite, got {value!r}")
        return number

    @classmethod
    def _parse_vector3d(cls, raw: Any, field_name: str) -> Vector3D:
        if not isinstance(raw, dict):
            raise MessageValidationError(f"{field_name} must be a JSON object.")
        return Vector3D(
            x=cls._parse_finite_float(raw.get("x"), f"{field_name}.x"),
            y=cls._parse_finite_float(raw.get("y"), f"{field_name}.y"),
            z=cls._parse_finite_float(raw.get("z"), f"{field_name}.z"),
        )

    @classmethod
    def _parse_optional_vector3d(
        cls,
        raw: Any,
        field_name: str,
    ) -> Vector3D | None:
        if raw is None:
            return None
        return cls._parse_vector3d(raw, field_name=field_name)

    @staticmethod
    def _require_non_empty_str(value: Any, field_name: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise MessageValidationError(
                f"{field_name} must be a non-empty string, got {value!r}"
            )
        return value

    @classmethod
    def _parse_optional_non_empty_str(
        cls,
        value: Any,
        field_name: str,
    ) -> str | None:
        if value is None:
            return None
        return cls._require_non_empty_str(value, field_name)

    @staticmethod
    def _parse_utc_timestamp(value: Any, field_name: str) -> datetime:
        if not isinstance(value, str) or not value.strip():
            raise MessageValidationError(
                f"{field_name} must be an ISO-8601 UTC string."
            )
        try:
            dt = datetime.fromisoformat(value)
        except ValueError as exc:
            raise MessageValidationError(
                f"Invalid ISO-8601 {field_name}: {value!r}"
            ) from exc

        if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
            raise MessageValidationError(
                f"{field_name} must use UTC timezone, got {value!r}"
            )
        return dt.astimezone(timezone.utc)
