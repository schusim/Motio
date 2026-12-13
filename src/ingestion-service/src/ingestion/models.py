"""Domain models for MQTT payloads and stream tracking results."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal


def format_utc_timestamp(dt: datetime) -> str:
    """Format an aware datetime as UTC ISO-8601 with millisecond precision."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware.")
    utc_dt = dt.astimezone(timezone.utc)
    return utc_dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class MessageValidationError(ValueError):
    """Raised when an incoming MQTT payload violates the specification."""


@dataclass(frozen=True)
class Vector3D:
    """Three-axis floating-point reading."""

    x: float
    y: float
    z: float

    def to_dict(self) -> dict[str, float]:
        """Serialize vector components into a JSON-compatible dictionary."""
        return {"x": self.x, "y": self.y, "z": self.z}


@dataclass(frozen=True)
class Measurement:
    """Validated IMU measurement parsed from the measurements topic."""

    device_id: str
    sensor_id: str
    boot_counter: int
    message_counter: int
    timestamp: datetime
    measurement_type: Literal["acceleration", "velocity", "position"]
    unit: str
    value: Vector3D
    angular_velocity: Vector3D | None = None
    reference_id: str | None = None


@dataclass(frozen=True)
class SensorError:
    """Validated sensor error parsed from the errors topic."""

    device_id: str
    sensor_id: str
    boot_counter: int
    message_counter: int
    code: str
    message: str
    timestamp: datetime | None = None


@dataclass(frozen=True)
class ConfigRequest:
    """Configuration command published to the sensor config topic."""

    request_id: str
    publish_rate_hz: float | None = None
    time_utc: datetime | None = None

    def to_payload(self) -> dict[str, Any]:
        """Serialize request to MQTT JSON dict omitting unset fields."""
        payload: dict[str, Any] = {"request_id": self.request_id}
        if self.publish_rate_hz is not None:
            payload["publish_rate_hz"] = self.publish_rate_hz
        if self.time_utc is not None:
            payload["time_utc"] = format_utc_timestamp(self.time_utc)
        return payload


@dataclass(frozen=True)
class ConfigAck:
    """Validated acknowledgement parsed from the config/ack topic."""

    request_id: str
    status: Literal["ok", "error"]
    publish_rate_hz: float | None = None
    time_utc: datetime | None = None
    message: str | None = None
