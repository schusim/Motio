"""thou shalt write tests - William Shakespeare"""

from sensor_simulator.device import Device

# monkeypatch generates a fake bootcounter so the test does not write into the real bootcounter
# (because "clean test never change files outside the test" - Philip 2026 Anno Domini)


def test_config_changes_publish_rate(monkeypatch):
    monkeypatch.setattr("sensor_simulator.device.boot_counter", lambda: 1)
    device = Device()
    device.config({"request_id": "cfg-1", "publish_rate_hz": 2})
    assert device.publish_rate == 2


def test_negative_rate_gets_rejected(monkeypatch):
    monkeypatch.setattr("sensor_simulator.device.boot_counter", lambda: 1)
    device = Device()
    device.config({"request_id": "cfg-1", "publish_rate_hz": -2})
    assert device.publish_rate == 10
