"""Configuration publishing and acknowledgement correlation."""

import json
import math
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from ingestion.models import ConfigAck, ConfigRequest
from ingestion.topics import TopicSet


def _default_utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ConfigManager:
    """Publishes sensor config commands and handles config/ack replies."""

    def __init__(
        self,
        publish_fn: Callable[[str, bytes], None],
        topics: TopicSet,
        utc_now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._publish_fn = publish_fn
        self._topics = topics
        self._utc_now_fn = utc_now_fn or _default_utc_now
        self._completed_request_ids: set[str] = set()

    def send_config(
        self,
        *,
        publish_rate_hz: float | None = None,
        time_utc: datetime | None = None,
        request_id: str | None = None,
    ) -> ConfigRequest:
        """Validate, track, and publish a sensor configuration request."""
        if publish_rate_hz is None and time_utc is None:
            raise ValueError(
                "At least one of publish_rate_hz or time_utc must be provided."
            )

        if publish_rate_hz is not None and (
            isinstance(publish_rate_hz, bool)
            or not math.isfinite(publish_rate_hz)
            or publish_rate_hz <= 0
        ):
            raise ValueError(
                f"publish_rate_hz must be a positive finite number: {publish_rate_hz!r}"
            )

        if time_utc is not None and (
            time_utc.tzinfo is None or time_utc.utcoffset() != timedelta(0)
        ):
            raise ValueError("time_utc must be timezone-aware UTC.")

        resolved_id = (
            f"config-{uuid4().hex[:8]}" if request_id is None else request_id.strip()
        )
        if not resolved_id:
            raise ValueError("request_id must not be empty.")

        request = ConfigRequest(
            request_id=resolved_id,
            publish_rate_hz=publish_rate_hz,
            time_utc=time_utc,
        )
        payload = json.dumps(request.to_payload()).encode("utf-8")
        self._publish_fn(self._topics.config, payload)
        return request

    def sync_time(self) -> ConfigRequest:
        """Send current UTC time to the sensor."""
        return self.send_config(time_utc=self._utc_now_fn())

    def handle_ack(self, ack: ConfigAck) -> bool:
        """Process a ConfigAck; returns False when a duplicate ack is ignored."""
        if ack.request_id in self._completed_request_ids:
            return False

        self._completed_request_ids.add(ack.request_id)
        return True
