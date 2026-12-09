"""Main program reads settings.py and creates the device with an imu sensor"""

from device_simulator.device import Device


def main():
    device = Device()
    try:
        device.run()
    except KeyboardInterrupt:
        print("Stopping simulator...")
    finally:
        device.client.stop()


if __name__ == "__main__":
    main()


r'''
run mqtt docker from /mqtt-broker:
docker compose up

from inside venv run device:
(.venv) jay@jaybook:~/Documents/FHGR/software_engineering/SW_engineeringProject/sensor_simulator$ 
python3 -m device_simulator 


publish message for config:
mosquitto_pub -h localhost -t sensors/v1/esp32-01/imu/imu-01/config \-m '{"request_id":"cfg-1","publish_rate_hz":2,"time_utc":"2026-12-07T10:00:00.000Z"}'

subscribe to measurement topic: 
mosquitto_sub -h localhost -t 'sensors/v1/esp32-01/imu/imu-01/#' -v
'''
