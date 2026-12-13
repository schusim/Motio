"""be nice to the device"""

import time

from sensor_simulator.messages import (
    ack_message_error,
    ack_message_success,
    measurement_message_imu,
    timestamp,
)
from sensor_simulator.mqtt_client import ACK_TOPIC, MEASUREMENT_TOPIC, MqttClient
from sensor_simulator.sensor import ImuSensor
from sensor_simulator.settings import (
    DEVICE_ID,
    HOST,
    PORT,
    PUBLISH_RATE_PER_SECOND,
    SENSOR_ID,
)
from sensor_simulator.storage import boot_counter


class Device:
    def __init__(self):
        self.boot_counter = boot_counter()
        self.message_counter = 0
        self.publish_rate = PUBLISH_RATE_PER_SECOND
        self.time_sync_done = False
        self.sensor = ImuSensor(SENSOR_ID)
        self.client = MqttClient(HOST, PORT, on_config=self.config)

    def run(self):
        self.client.start()
        while True:
            # check if synced
            if self.time_sync_done == False:
                time.sleep(0.1)
                continue

            # readout sensor
            accel, ang_vel = self.sensor.get_current_values()

            # create message
            data_msg = measurement_message_imu(
                DEVICE_ID,
                SENSOR_ID,
                self.boot_counter,
                timestamp(),
                self.message_counter,
                accel,
                ang_vel,
            )

            self.client.publish(MEASUREMENT_TOPIC, data_msg)
            self.message_counter += 1
            time.sleep(1 / self.publish_rate)

    def config(self, recieved_data):

        request_id = recieved_data.get("request_id")
        rate = recieved_data.get("publish_rate_hz")
        current_time = recieved_data.get("time_utc")

        if rate is None and current_time is None:
            self.client.publish(
                ACK_TOPIC, ack_message_error(request_id, "data recieved is no good")
            )
            return

        if rate is not None and (not isinstance(rate, (int, float)) or rate <= 0):
            self.client.publish(
                ACK_TOPIC,
                ack_message_error(
                    request_id, "publish_rate_hz must be positive - bob marley"
                ),
            )
            return

        if rate is not None:
            self.publish_rate = rate

        if current_time is not None:
            self.time_sync_done = True

        self.client.publish(ACK_TOPIC, ack_message_success(request_id, rate))
