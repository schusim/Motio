"""thou shalt write tests - William Shakespeare"""

from sensor_simulator.sensor import ImuSensor


def test_imu_sensor():
    imu = ImuSensor("1")

    values = imu.get_current_values()
    assert values[0]["z"] <= 10.5
    assert values[0]["z"] >= 9.0
