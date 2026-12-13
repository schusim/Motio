"""mqtt client concept derived from https://github.com/eclipse-paho/paho.mqtt.python/blob/master/examples/client_mqtt_clear_retain.py and simplified with claude because i had no f**** clue what to do"""

import json

import paho.mqtt.client as mqtt

from sensor_simulator.settings import DEVICE_ID, SENSOR_ID

BASE_TOPIC = f"sensors/v1/{DEVICE_ID}/imu/{SENSOR_ID}/"
MEASUREMENT_TOPIC = BASE_TOPIC + "measurements"
CONFIG_TOPIC = BASE_TOPIC + "config"
ACK_TOPIC = BASE_TOPIC + "config/ack"


class MqttClient:
    def __init__(self, host, port, on_config):
        self.host = host
        self.port = port
        self.on_config = on_config

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"{DEVICE_ID}-sim"
        )
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def start(self):
        self.client.connect_async(self.host, self.port)
        self.client.loop_start()

    def stop(self):
        self.client.disconnect()
        self.client.loop_stop()

    def publish(self, topic, payload):
        self.client.publish(topic, json.dumps(payload), qos=1)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"Connection failed: {reason_code}")
            return
        print("Connected to broker")
        client.subscribe(CONFIG_TOPIC, qos=1)

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except json.JSONDecodeError:
            print(f"Invalid JSON on {msg.topic}: {msg.payload!r}")
            return
        self.on_config(data)
