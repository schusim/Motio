"""Duplicate detection per sensor stream."""

from ingestion.models import Measurement, SensorError


class StreamTracker:
    """Tracks seen (boot_counter, message_counter) pairs per device/sensor."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], dict[int, set[int]]] = {}

    def is_duplicate_measurement(self, measurement: Measurement) -> bool:
        """Return True if this measurement counter was already seen."""
        return self._mark_seen(
            measurement.device_id,
            measurement.sensor_id,
            measurement.boot_counter,
            measurement.message_counter,
        )

    def is_duplicate_error(self, error: SensorError) -> bool:
        """Return True if this error counter was already seen."""
        return self._mark_seen(
            error.device_id,
            error.sensor_id,
            error.boot_counter,
            error.message_counter,
        )

    def _mark_seen(
        self,
        device_id: str,
        sensor_id: str,
        boot_counter: int,
        message_counter: int,
    ) -> bool:
        by_boot = self._seen.setdefault((device_id, sensor_id), {})
        seen_counters = by_boot.setdefault(boot_counter, set())
        if message_counter in seen_counters:
            return True
        seen_counters.add(message_counter)
        return False
