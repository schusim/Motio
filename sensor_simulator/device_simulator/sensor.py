"""sensor base class and imu class implementeaiton"""

import math as np
import random
from abc import ABC, abstractmethod


class Sensor(ABC):
    def __init__(self, sensor_id, sensor_type):
        self._sensor_id = sensor_id
        self._sensor_type = sensor_type

    @abstractmethod
    def get_current_values(self):
        pass

    # TODO: maybe if we switch to a real esp32:
    def init_sensor(self):
        pass


# generates randomized samples that should follow a circular pattern in the Ebene
class ImuSensor(Sensor):
    def __init__(self, sensor_id):
        super().__init__(sensor_id, "imu")
        self.tau = 0

    def get_current_values(self):
        self.tau += 0.01
        if self.tau > 2 * np.pi:
            self.tau -= 2 * np.pi

        acceleration = {
            "x": round(0.5 * np.cos(self.tau) + random.gauss(0, 0.01), 3),
            "y": round(0.5 * np.sin(self.tau) + random.gauss(0, 0.01), 3),
            "z": round(9.81 + random.gauss(0, 0.1), 3),
        }

        # TODO: match angular_velocity to a circular pattern like acceleration does. egal for now
        angular_velocity = {
            "x": round(0.50 + random.gauss(0, 0.01), 3),
            "y": round(-0.20 + random.gauss(0, 0.01), 3),
            "z": round(0.00 + random.gauss(0, 0.01), 3),
        }

        return acceleration, angular_velocity
