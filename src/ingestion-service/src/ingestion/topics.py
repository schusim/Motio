"""MQTT topic derivation from a configured sensor topic prefix."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TopicSet:
    """Full set of MQTT topics for one device sensor."""

    prefix: str
    device_id: str
    sensor_type: str
    sensor_id: str

    @property
    def measurements(self) -> str:
        """Topic for incoming sensor measurements."""
        return f"{self.prefix}/measurements"

    @property
    def errors(self) -> str:
        """Topic for incoming sensor error messages."""
        return f"{self.prefix}/errors"

    @property
    def config(self) -> str:
        """Topic for outgoing configuration commands."""
        return f"{self.prefix}/config"

    @property
    def config_ack(self) -> str:
        """Topic for incoming configuration acknowledgements."""
        return f"{self.prefix}/config/ack"

    @property
    def subscribe_topics(self) -> tuple[str, str, str]:
        """All topics the ingestion service subscribes to."""
        return (self.measurements, self.errors, self.config_ack)

    @classmethod
    def from_prefix(cls, prefix: str) -> "TopicSet":
        """Parse and validate `sensors/v1/<device_id>/<sensor_type>/<sensor_id>`."""
        normalized = prefix.strip().rstrip("/")
        parts = normalized.split("/")
        if len(parts) != 5 or any(not part for part in parts):
            raise ValueError(
                "topic_prefix must match "
                "'sensors/v1/<device_id>/<sensor_type>/<sensor_id>': "
                f"{prefix!r}"
            )
        if parts[0] != "sensors" or parts[1] != "v1":
            raise ValueError(f"topic_prefix must start with 'sensors/v1/': {prefix!r}")
        return cls(
            prefix=normalized,
            device_id=parts[2],
            sensor_type=parts[3],
            sensor_id=parts[4],
        )
