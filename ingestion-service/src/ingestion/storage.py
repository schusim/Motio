"""Storage interface and PostgREST / in-memory implementations."""

from typing import Any, Protocol

import requests

from ingestion.config import StorageConfig
from ingestion.models import ConfigAck, Measurement, SensorError, format_utc_timestamp


class StorageError(RuntimeError):
    """Raised when persisting records to the storage backend fails."""


class Storage(Protocol):
    """Persistence interface for validated sensor data and config results."""

    def save_measurement(self, measurement: Measurement) -> None:
        """Persist one validated measurement."""

    def save_error(self, error: SensorError) -> None:
        """Persist one validated sensor error."""

    def save_config_ack(
        self,
        device_id: str,
        sensor_id: str,
        ack: ConfigAck,
    ) -> None:
        """Persist one validated configuration acknowledgement."""

    def close(self) -> None:
        """Release underlying storage resources."""


class PostgrestStorage:
    """Persists records to PostgreSQL via a PostgREST HTTP API."""

    def __init__(
        self,
        config: StorageConfig,
        session: requests.Session | None = None,
    ) -> None:
        self._config = config
        self._owns_session = session is None
        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "Content-Type": "application/json",
                "Prefer": "return=minimal",
            }
        )
        if config.auth_token:
            self._session.headers["Authorization"] = f"Bearer {config.auth_token}"

    def save_measurement(self, measurement: Measurement) -> None:
        """POST a measurement record to the PostgREST measurements endpoint."""
        data_payload: dict[str, Any] = {
            "unit": measurement.unit,
            "value": measurement.value.to_dict(),
        }
        if measurement.angular_velocity is not None:
            data_payload["angular_velocity"] = measurement.angular_velocity.to_dict()
        if measurement.reference_id is not None:
            data_payload["reference_id"] = measurement.reference_id

        body = {
            "device_id": measurement.device_id,
            "sensor_id": measurement.sensor_id,
            "timestamp": format_utc_timestamp(measurement.timestamp),
            "measurement_type": measurement.measurement_type,
            "boot_counter": measurement.boot_counter,
            "message_counter": measurement.message_counter,
            "data": data_payload,
        }
        self._post(self._config.measurements_endpoint, body)

    def save_error(self, error: SensorError) -> None:
        """POST a sensor error record to the PostgREST errors endpoint."""
        body = {
            "device_id": error.device_id,
            "sensor_id": error.sensor_id,
            "timestamp": (
                None
                if error.timestamp is None
                else format_utc_timestamp(error.timestamp)
            ),
            "boot_counter": error.boot_counter,
            "message_counter": error.message_counter,
            "code": error.code,
            "message": error.message,
        }
        self._post(self._config.errors_endpoint, body)

    def save_config_ack(
        self,
        device_id: str,
        sensor_id: str,
        ack: ConfigAck,
    ) -> None:
        """POST a config acknowledgement record to the PostgREST config endpoint."""
        body = {
            "device_id": device_id,
            "sensor_id": sensor_id,
            "request_id": ack.request_id,
            "status": ack.status,
            "publish_rate_hz": ack.publish_rate_hz,
            "time_utc": (
                None if ack.time_utc is None else format_utc_timestamp(ack.time_utc)
            ),
            "message": ack.message,
        }
        self._post(self._config.configs_endpoint, body)

    def close(self) -> None:
        """Close the HTTP session if owned by this instance."""
        if self._owns_session:
            self._session.close()

    def _post(self, endpoint: str, payload: dict[str, Any]) -> None:
        url = f"{self._config.url}/{endpoint.lstrip('/')}"
        try:
            response = self._session.post(
                url,
                json=payload,
                timeout=self._config.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise StorageError(f"POST {url} failed: {exc}") from exc

        if response.status_code >= 400:
            raise StorageError(
                f"POST {url} returned HTTP {response.status_code}: {response.text}"
            )


class InMemoryStorage:
    """In-memory storage implementation for tests and local dry runs."""

    def __init__(self) -> None:
        self.measurements: list[Measurement] = []
        self.errors: list[SensorError] = []
        self.config_acks: list[tuple[str, str, ConfigAck]] = []

    def save_measurement(self, measurement: Measurement) -> None:
        """Append measurement in memory."""
        self.measurements.append(measurement)

    def save_error(self, error: SensorError) -> None:
        """Append sensor error in memory."""
        self.errors.append(error)

    def save_config_ack(
        self,
        device_id: str,
        sensor_id: str,
        ack: ConfigAck,
    ) -> None:
        """Append configuration acknowledgement in memory."""
        self.config_acks.append((device_id, sensor_id, ack))

    def close(self) -> None:
        """No-op cleanup for in-memory storage."""
