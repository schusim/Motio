"""Storage interface and PostgREST / in-memory implementations."""

import logging
from typing import Any, Protocol

import requests

from ingestion.config import StorageConfig
from ingestion.models import ConfigAck, Measurement, SensorError, format_utc_timestamp

logger = logging.getLogger(__name__)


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
        self._device_ids: dict[str, int] = {}
        self._sensor_ids: dict[tuple[int, str], int] = {}
        self._next_ids: dict[tuple[str, int, int], int] = {}

    def save_measurement(self, measurement: Measurement) -> None:
        """POST a measurement record to the PostgREST measurements endpoint."""
        device_id, sensor_id = self._resolve_sensor_keys(
            measurement.device_id,
            measurement.sensor_id,
        )
        measurement_id = self._peek_next_id(
            self._config.measurements_endpoint,
            "measurement_id",
            device_id,
            sensor_id,
        )
        data_payload: dict[str, Any] = {
            "unit": measurement.unit,
            "value": measurement.value.to_dict(),
        }
        if measurement.angular_velocity is not None:
            data_payload["angular_velocity"] = measurement.angular_velocity.to_dict()
        if measurement.reference_id is not None:
            data_payload["reference_id"] = measurement.reference_id

        body = {
            "device_id": device_id,
            "sensor_id": sensor_id,
            "measurement_id": measurement_id,
            "timestamp": format_utc_timestamp(measurement.timestamp),
            "measurement_type": measurement.measurement_type,
            "boot_counter": measurement.boot_counter,
            "message_counter": measurement.message_counter,
            "data": data_payload,
        }
        self._post(self._config.measurements_endpoint, body)
        self._advance_next_id(
            self._config.measurements_endpoint,
            device_id,
            sensor_id,
            measurement_id,
        )

    def save_error(self, error: SensorError) -> None:
        """POST a sensor error record to the PostgREST errors endpoint."""
        device_id, sensor_id = self._resolve_sensor_keys(
            error.device_id,
            error.sensor_id,
        )
        error_id = self._peek_next_id(
            self._config.errors_endpoint,
            "error_id",
            device_id,
            sensor_id,
        )
        body = {
            "device_id": device_id,
            "sensor_id": sensor_id,
            "error_id": error_id,
            "timestamp": (
                None
                if error.timestamp is None
                else format_utc_timestamp(error.timestamp)
            ),
            "measurement_type": None,
            "boot_counter": error.boot_counter,
            "message_counter": error.message_counter,
            "data": {
                "code": error.code,
                "message": error.message,
            },
        }
        self._post(self._config.errors_endpoint, body)
        self._advance_next_id(
            self._config.errors_endpoint,
            device_id,
            sensor_id,
            error_id,
        )

    def save_config_ack(
        self,
        device_id: str,
        sensor_id: str,
        ack: ConfigAck,
    ) -> None:
        """POST a config acknowledgement record to the PostgREST config endpoint."""
        db_device_id, db_sensor_id = self._resolve_sensor_keys(device_id, sensor_id)
        config_id = self._peek_next_id(
            self._config.configs_endpoint,
            "config_id",
            db_device_id,
            db_sensor_id,
        )
        body = {
            "device_id": db_device_id,
            "sensor_id": db_sensor_id,
            "config_id": config_id,
            "timestamp": (
                None if ack.time_utc is None else format_utc_timestamp(ack.time_utc)
            ),
            "refresh_rate": (
                None if ack.publish_rate_hz is None else round(ack.publish_rate_hz)
            ),
        }
        self._post(self._config.configs_endpoint, body)
        self._advance_next_id(
            self._config.configs_endpoint,
            db_device_id,
            db_sensor_id,
            config_id,
        )

    def close(self) -> None:
        """Close the HTTP session if owned by this instance."""
        if self._owns_session:
            self._session.close()

    def _resolve_sensor_keys(
        self,
        device_name: str,
        sensor_name: str,
    ) -> tuple[int, int]:
        device_id = self._ensure_device_id(device_name)
        sensor_id = self._ensure_sensor_id(device_id, sensor_name)
        return device_id, sensor_id

    def _ensure_device_id(self, device_name: str) -> int:
        cached = self._device_ids.get(device_name)
        if cached is not None:
            return cached

        rows = self._get(
            self._config.devices_endpoint,
            {
                "device_name": f"eq.{device_name}",
                "select": "device_id",
                "limit": "1",
            },
        )
        if rows:
            device_id = int(rows[0]["device_id"])
        else:
            latest = self._get(
                self._config.devices_endpoint,
                {
                    "select": "device_id",
                    "order": "device_id.desc",
                    "limit": "1",
                },
            )
            device_id = int(latest[0]["device_id"]) + 1 if latest else 1
            self._post(
                self._config.devices_endpoint,
                {"device_id": device_id, "device_name": device_name},
            )
            logger.info(
                "Registered device %r with device_id=%d",
                device_name,
                device_id,
            )

        self._device_ids[device_name] = device_id
        return device_id

    def _ensure_sensor_id(self, device_id: int, sensor_name: str) -> int:
        key = (device_id, sensor_name)
        cached = self._sensor_ids.get(key)
        if cached is not None:
            return cached

        rows = self._get(
            self._config.sensors_endpoint,
            {
                "device_id": f"eq.{device_id}",
                "sensor_name": f"eq.{sensor_name}",
                "select": "sensor_id",
                "limit": "1",
            },
        )
        if rows:
            sensor_id = int(rows[0]["sensor_id"])
        else:
            latest = self._get(
                self._config.sensors_endpoint,
                {
                    "device_id": f"eq.{device_id}",
                    "select": "sensor_id",
                    "order": "sensor_id.desc",
                    "limit": "1",
                },
            )
            sensor_id = int(latest[0]["sensor_id"]) + 1 if latest else 1
            self._post(
                self._config.sensors_endpoint,
                {
                    "device_id": device_id,
                    "sensor_id": sensor_id,
                    "sensor_name": sensor_name,
                },
            )
            logger.info(
                "Registered sensor %r (device_id=%d) with sensor_id=%d",
                sensor_name,
                device_id,
                sensor_id,
            )

        self._sensor_ids[key] = sensor_id
        return sensor_id

    def _peek_next_id(
        self,
        endpoint: str,
        id_column: str,
        device_id: int,
        sensor_id: int,
    ) -> int:
        key = (endpoint, device_id, sensor_id)
        cached = self._next_ids.get(key)
        if cached is not None:
            return cached

        latest = self._get(
            endpoint,
            {
                "device_id": f"eq.{device_id}",
                "sensor_id": f"eq.{sensor_id}",
                "select": id_column,
                "order": f"{id_column}.desc",
                "limit": "1",
            },
        )
        next_id = int(latest[0][id_column]) + 1 if latest else 1
        self._next_ids[key] = next_id
        return next_id

    def _advance_next_id(
        self,
        endpoint: str,
        device_id: int,
        sensor_id: int,
        used_id: int,
    ) -> None:
        self._next_ids[(endpoint, device_id, sensor_id)] = used_id + 1

    def _get(self, endpoint: str, params: dict[str, str]) -> list[dict[str, Any]]:
        url = f"{self._config.url}/{endpoint.lstrip('/')}"
        try:
            response = self._session.get(
                url,
                params=params,
                timeout=self._config.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise StorageError(f"GET {url} failed: {exc}") from exc

        if response.status_code >= 400:
            raise StorageError(
                f"GET {url} returned HTTP {response.status_code}: {response.text}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise StorageError(f"GET {url} returned invalid JSON: {exc}") from exc

        if not isinstance(payload, list):
            raise StorageError(f"GET {url} returned unexpected payload: {payload!r}")
        return payload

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
