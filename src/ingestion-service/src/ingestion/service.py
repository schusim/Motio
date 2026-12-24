"""Main orchestrator coordinating MQTT routing, validation, tracking, and storage."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from threading import Event, Lock
from typing import TYPE_CHECKING

from ingestion.config import IngestionConfig
from ingestion.config_manager import ConfigManager
from ingestion.models import MessageValidationError
from ingestion.storage import PostgrestStorage, Storage, StorageError
from ingestion.topics import TopicSet
from ingestion.tracker import StreamTracker
from ingestion.validator import MessageValidator

if TYPE_CHECKING:
    from ingestion.mqtt_client import MqttTransport

logger = logging.getLogger(__name__)


class IngestionService:
    """Coordinates incoming MQTT messages, sequence checks, config sync, and storage."""

    def __init__(
        self,
        topics: TopicSet,
        validator: MessageValidator,
        tracker: StreamTracker,
        storage: Storage,
        config_manager: ConfigManager,
        transport: MqttTransport,
        sync_time_on_connect: bool = True,
        sync_retry_interval_seconds: float = 5.0,
        stream_timeout_seconds: float = 15.0,
        monotonic_fn: Callable[[], float] | None = None,
    ) -> None:
        self._topics = topics
        self._validator = validator
        self._tracker = tracker
        self._storage = storage
        self._config_manager = config_manager
        self._transport = transport
        self._sync_time_on_connect = sync_time_on_connect
        self._sync_retry_interval_seconds = sync_retry_interval_seconds
        self._stream_timeout_seconds = stream_timeout_seconds
        self._monotonic = monotonic_fn or time.monotonic
        self._sync_lock = Lock()
        self._connected = False
        self._sensor_synced = False
        self._last_activity_at: float | None = None

    @classmethod
    def from_config(
        cls,
        config: IngestionConfig,
        storage: Storage | None = None,
        transport: MqttTransport | None = None,
        monotonic_fn: Callable[[], float] | None = None,
    ) -> IngestionService:
        """Wire all components from an IngestionConfig instance."""
        topics = TopicSet.from_prefix(config.mqtt.topic_prefix)
        validator = MessageValidator(
            expected_device_id=topics.device_id,
            expected_sensor_id=topics.sensor_id,
        )
        tracker = StreamTracker()
        resolved_storage = storage or PostgrestStorage(config.storage)

        service_ref: list[IngestionService] = []

        def publish_message(topic: str, payload: bytes) -> None:
            resolved_transport.publish(topic, payload, qos=1, retain=False)

        def on_message(topic: str, payload: bytes) -> None:
            if service_ref:
                service_ref[0].handle_message(topic, payload)

        def on_connected() -> None:
            if service_ref:
                service_ref[0].on_connected()

        if transport is None:
            from ingestion.mqtt_client import PahoMqttTransport

            resolved_transport: MqttTransport = PahoMqttTransport(
                config=config.mqtt,
                subscribe_topics=topics.subscribe_topics,
                on_message=on_message,
                on_connected=on_connected,
            )
        else:
            resolved_transport = transport

        config_manager = ConfigManager(
            publish_fn=publish_message,
            topics=topics,
        )

        service = cls(
            topics=topics,
            validator=validator,
            tracker=tracker,
            storage=resolved_storage,
            config_manager=config_manager,
            transport=resolved_transport,
            sync_time_on_connect=config.timing.sync_time_on_connect,
            sync_retry_interval_seconds=config.timing.sync_retry_interval_seconds,
            stream_timeout_seconds=config.timing.stream_timeout_seconds,
            monotonic_fn=monotonic_fn,
        )
        service_ref.append(service)
        return service

    def start(self) -> None:
        """Start the MQTT transport."""
        self._transport.connect_and_start()

    def stop(self) -> None:
        """Stop MQTT transport and close storage."""
        self._transport.stop()
        self._storage.close()

    def on_connected(self) -> None:
        """Sync sensor clock on broker (re)connect."""
        with self._sync_lock:
            self._connected = True
            self._sensor_synced = False
        if self._sync_time_on_connect:
            self._publish_time_sync()

    def check_time_sync(self) -> bool:
        """Re-send UTC time sync when the sensor has not synced or went silent."""
        if not self._sync_time_on_connect:
            return False

        now = self._monotonic()
        with self._sync_lock:
            if not self._connected:
                return False
            if self._sensor_synced:
                if (
                    self._stream_timeout_seconds > 0
                    and self._last_activity_at is not None
                    and now - self._last_activity_at >= self._stream_timeout_seconds
                ):
                    logger.info(
                        "No sensor activity for %.1fs; re-sending UTC time sync.",
                        now - self._last_activity_at,
                    )
                    self._sensor_synced = False
                else:
                    return False

        self._publish_time_sync()
        return True

    def _publish_time_sync(self) -> None:
        request = self._config_manager.sync_time()
        logger.info(
            "Published UTC time sync to %s (request_id=%s)",
            self._topics.config,
            request.request_id,
        )

    def _mark_sensor_synced(self) -> None:
        with self._sync_lock:
            self._sensor_synced = True
            self._last_activity_at = self._monotonic()

    def handle_message(self, topic: str, payload: bytes) -> None:
        """Route, validate, track, and persist an incoming MQTT message."""
        try:
            if topic == self._topics.measurements:
                print("handle measurement")
                self._handle_measurement(payload)
            elif topic == self._topics.errors:
                self._handle_error(payload)
            elif topic == self._topics.config_ack:
                print("handle config ack")
                self._handle_config_ack(payload)
            else:
                logger.debug("Ignoring message on unexpected topic: %s", topic)
        except MessageValidationError as exc:
            logger.warning("Validation failed on %s: %s", topic, exc)
        except StorageError as exc:
            logger.error("Storage failed for %s: %s", topic, exc)

    def run_forever(self, stop_event: Event) -> None:
        """Start ingestion and block until stop_event is set."""
        self.start()
        try:
            if self._sync_time_on_connect and self._sync_retry_interval_seconds > 0:
                while not stop_event.wait(timeout=self._sync_retry_interval_seconds):
                    self.check_time_sync()
            else:
                stop_event.wait()
        finally:
            self.stop()

    def _handle_measurement(self, payload: bytes) -> None:
        measurement = self._validator.parse_measurement(payload)
        self._mark_sensor_synced()
        if self._tracker.is_duplicate_measurement(measurement):
            logger.debug(
                "Skipping duplicate measurement (boot=%d, msg=%d)",
                measurement.boot_counter,
                measurement.message_counter,
            )
            return

        self._storage.save_measurement(measurement)
        logger.info(
            "Stored measurement %s/%s (type=%s, boot=%d, msg=%d)",
            measurement.device_id,
            measurement.sensor_id,
            measurement.measurement_type,
            measurement.boot_counter,
            measurement.message_counter,
        )

    def _handle_error(self, payload: bytes) -> None:
        sensor_error = self._validator.parse_error(payload)
        if self._tracker.is_duplicate_error(sensor_error):
            logger.debug(
                "Skipping duplicate error (boot=%d, msg=%d)",
                sensor_error.boot_counter,
                sensor_error.message_counter,
            )
            return

        self._storage.save_error(sensor_error)
        logger.info(
            "Stored sensor error %s/%s (code=%s, boot=%d, msg=%d)",
            sensor_error.device_id,
            sensor_error.sensor_id,
            sensor_error.code,
            sensor_error.boot_counter,
            sensor_error.message_counter,
        )

    def _handle_config_ack(self, payload: bytes) -> None:
        ack = self._validator.parse_config_ack(payload)
        if ack.status == "ok":
            self._mark_sensor_synced()
        if not self._config_manager.handle_ack(ack):
            logger.debug(
                "Skipping duplicate config/ack (request_id=%s)", ack.request_id
            )
            return
        self._storage.save_config_ack(
            self._topics.device_id,
            self._topics.sensor_id,
            ack,
        )
        logger.info(
            "Stored config/ack %s/%s (request_id=%s, status=%s)",
            self._topics.device_id,
            self._topics.sensor_id,
            ack.request_id,
            ack.status,
        )
