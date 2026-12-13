"""settings for the simulator"""

import os

HOST = os.environ.get("MQTT_HOST", "localhost")
# TODO: in the docker-compose.yml set MQTT_HOST=mosquitto
PORT = int(os.environ.get("MQTT_PORT", "1883"))

DEVICE_ID = "esp32-01"
SENSOR_ID = "imu-01"
PUBLISH_RATE_PER_SECOND = 10
BOOT_COUNTER_PATH = "storage.json"
