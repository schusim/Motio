"""MQTT transport abstraction and paho-mqtt client wrapper."""

import logging
from collections.abc import Callable, Sequence
from typing import Any, Protocol

import paho.mqtt.client as mqtt

from ingestion.config import MqttConfig

logger = logging.getLogger(__name__)


class MqttTransport(Protocol):
    """Transport abstraction separating MQTT client I/O from business logic."""

    def connect_and_start(self) -> None:
        """Initiate broker connection and start background network loop."""

    def publish(
        self,
        topic: str,
        payload: bytes,
        qos: int = 1,
        retain: bool = False,
    ) -> None:
        """Publish a message to the broker."""

    def stop(self) -> None:
        """Disconnect cleanly and stop the network loop."""


class PahoMqttTransport:
    """Paho MQTT v2 client using clean sessions, QoS 1, and auto-reconnect."""

    def __init__(
        self,
        config: MqttConfig,
        subscribe_topics: Sequence[str],
        on_message: Callable[[str, bytes], None],
        on_connected: Callable[[], None] | None = None,
    ) -> None:
        self._config = config
        self._subscribe_topics = tuple(subscribe_topics)
        self._on_message_cb = on_message
        self._on_connected_cb = on_connected

        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            clean_session=True,
        )
        if config.username is not None:
            self._client.username_pw_set(config.username, config.password)

        self._client.reconnect_delay_set(
            min_delay=config.reconnect_min_delay,
            max_delay=config.reconnect_max_delay,
        )
        self._client.on_connect = self._handle_connect
        self._client.on_message = self._handle_message

    def connect_and_start(self) -> None:
        """Connect asynchronously so outages retry automatically without crashing."""
        logger.info(
            "Connecting to MQTT broker %s:%d",
            self._config.host,
            self._config.port,
        )
        self._client.connect_async(
            self._config.host,
            self._config.port,
            keepalive=self._config.keepalive_seconds,
        )
        self._client.loop_start()

    def publish(
        self,
        topic: str,
        payload: bytes,
        qos: int = 1,
        retain: bool = False,
    ) -> None:
        """Publish payload to a topic."""
        self._client.publish(topic, payload=payload, qos=qos, retain=retain)

    def stop(self) -> None:
        """Disconnect from the broker and stop the Paho network thread."""
        logger.info("Disconnecting from MQTT broker.")
        self._client.disconnect()
        self._client.loop_stop()

    def _handle_connect(
        self,
        client: mqtt.Client,
        _userdata: Any,
        _flags: Any,
        reason_code: Any,
        _properties: Any,
    ) -> None:
        if reason_code.is_failure:
            logger.error("MQTT broker connection failed: %s", reason_code)
            return

        logger.info(
            "Connected to MQTT broker; subscribing to %d topics: %s",
            len(self._subscribe_topics),
            ", ".join(self._subscribe_topics),
        )
        for topic in self._subscribe_topics:
            client.subscribe(topic, qos=1)
        if self._on_connected_cb is not None:
            try:
                self._on_connected_cb()
            except Exception:
                logger.exception("Error in on_connected callback")

    def _handle_message(
        self,
        _client: mqtt.Client,
        _userdata: Any,
        message: mqtt.MQTTMessage,
    ) -> None:
        try:
            self._on_message_cb(message.topic, message.payload)
        except Exception:
            logger.exception("Unhandled error while processing topic %s", message.topic)
