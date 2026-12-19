"""Tests for ConfigManager."""

import json
from datetime import datetime, timezone

import pytest
from ingestion.config_manager import ConfigManager
from ingestion.models import ConfigAck
from ingestion.topics import TopicSet


def test_send_config_and_sync_time() -> None:
    published: list[tuple[str, bytes]] = []
    topics = TopicSet.from_prefix("sensors/v1/esp32-01/imu/imu-01")
    fixed_now = datetime(2026, 11, 14, 10, 15, 30, 123000, tzinfo=timezone.utc)

    manager = ConfigManager(
        publish_fn=lambda t, p: published.append((t, p)),
        topics=topics,
        utc_now_fn=lambda: fixed_now,
    )

    req = manager.sync_time()
    assert len(published) == 1
    assert published[0][0] == topics.config
    payload = json.loads(published[0][1].decode("utf-8"))
    assert payload == {
        "request_id": req.request_id,
        "time_utc": "2026-11-14T10:15:30.123Z",
    }

    req_rate = manager.send_config(publish_rate_hz=20.0, request_id="cfg-20")
    assert req_rate.request_id == "cfg-20"
    payload_rate = json.loads(published[1][1].decode("utf-8"))
    assert payload_rate == {"request_id": "cfg-20", "publish_rate_hz": 20.0}


def test_send_config_validation() -> None:
    topics = TopicSet.from_prefix("sensors/v1/esp32-01/imu/imu-01")
    manager = ConfigManager(publish_fn=lambda _t, _p: None, topics=topics)

    with pytest.raises(ValueError):
        manager.send_config()

    with pytest.raises(ValueError):
        manager.send_config(publish_rate_hz=0)

    with pytest.raises(ValueError):
        manager.send_config(time_utc=datetime(2026, 11, 14, 10, 15, 30))  # noqa: DTZ001


def test_handle_ack_dedup() -> None:
    topics = TopicSet.from_prefix("sensors/v1/esp32-01/imu/imu-01")
    manager = ConfigManager(publish_fn=lambda _t, _p: None, topics=topics)

    req = manager.send_config(publish_rate_hz=5.0, request_id="cfg-01")
    ack = ConfigAck(
        request_id=req.request_id,
        status="ok",
        publish_rate_hz=5.0,
        time_utc=datetime(2026, 11, 14, 10, 15, 30, tzinfo=timezone.utc),
    )

    assert manager.handle_ack(ack) is True
    # Duplicate ack with same request_id is ignored.
    assert manager.handle_ack(ack) is False

    err_ack = ConfigAck(
        request_id="cfg-02",
        status="error",
        message="Unsupported rate",
    )
    assert manager.handle_ack(err_ack) is True
