# Ingestion Service

Run all commands from the **repository root** (`SW_engineeringProject/`).

The ingestion service (`src/main.py`) runs continuously: it connects to the
Mosquitto MQTT broker using clean sessions, QoS 1, and automatic reconnect
backoff; synchronises the sensor UTC clock on connect; validates incoming
`measurements`, `errors`, and `config/ack` payloads against the
[MQTT API Specification](../../docs/API/MQTT/MQTT_API-Specification.md);
deduplicates `(boot_counter, message_counter)` pairs and `config/ack`
`request_id`s; and forwards validated records to the configured PostgREST
storage API.

## Architecture

```mermaid
flowchart TD
    ConfigFile["config.ini & Env Vars"] --> ConfigLoader["ConfigLoader (config.py)"]
    ConfigLoader --> Main["main.py"]
    Main --> Service["IngestionService (service.py)"]

    Broker["Mosquitto MQTT Broker"] -->|"measurements, errors, config/ack"| Transport["PahoMqttTransport (mqtt_client.py)"]
    Transport -->|"config (UTC time sync)"| Broker
    Transport -->|"on_message / on_connected"| Service

    Service -->|"parse & validate"| Validator["MessageValidator (validator.py)"]
    Service -->|"deduplicate counters"| Tracker["StreamTracker (tracker.py)"]
    Service -->|"sync_time & ack dedup"| ConfigMgr["ConfigManager (config_manager.py)"]
    ConfigMgr -->|"publish"| Transport
    Service -->|"save validated records"| Storage["PostgrestStorage (storage.py)"]

    Storage -->|"GET/POST /device, /sensor, /measurement, /error, /config"| PostgREST["PostgREST API"]
```

### Module Overview

| Module | Responsibility |
| --- | --- |
| [`src/main.py`](src/main.py) | CLI entrypoint; resolves the config path and runs `IngestionService` until interrupted. |
| [`src/ingestion/config.py`](src/ingestion/config.py) | Loads and validates `config.ini` settings and credential environment variables. |
| [`src/ingestion/topics.py`](src/ingestion/topics.py) | Parses `topic_prefix` (`sensors/v1/<device_id>/<sensor_type>/<sensor_id>`) into full MQTT topics. |
| [`src/ingestion/mqtt_client.py`](src/ingestion/mqtt_client.py) | `MqttTransport` protocol and `PahoMqttTransport` (paho-mqtt v2, clean sessions, QoS 1, async reconnect). |
| [`src/ingestion/models.py`](src/ingestion/models.py) | Domain models (`Vector3D`, `Measurement`, `SensorError`, `ConfigRequest`, `ConfigAck`) and UTC timestamp formatting. |
| [`src/ingestion/validator.py`](src/ingestion/validator.py) | Strict UTF-8 JSON and schema validation (IDs, counters, finite floats, UTC ISO-8601 timestamps, units, error codes). |
| [`src/ingestion/tracker.py`](src/ingestion/tracker.py) | `StreamTracker` deduplicating `(boot_counter, message_counter)` pairs per `(device_id, sensor_id)`. |
| [`src/ingestion/config_manager.py`](src/ingestion/config_manager.py) | Publishes sensor config commands (including UTC time sync) and deduplicates `config/ack` replies by `request_id`. |
| [`src/ingestion/storage.py`](src/ingestion/storage.py) | `Storage` protocol, `PostgrestStorage` (resolves integer device/sensor keys and persists via PostgREST), and `InMemoryStorage` for tests/dry runs. |
| [`src/ingestion/service.py`](src/ingestion/service.py) | `IngestionService` orchestrator wiring MQTT transport, validation, tracking, config sync, and storage. |

## MQTT Topics & Storage Mapping

All topics are derived from `mqtt.topic_prefix` (format:
`sensors/v1/<device_id>/<sensor_type>/<sensor_id>`):

| Direction | MQTT Topic | PostgREST Endpoint | Notes |
| --- | --- | --- | --- |
| Subscribe | `<prefix>/measurements` | `POST /<measurements_endpoint>` | Validates `acceleration`, `velocity`, and `position` readings; deduplicates by `(boot_counter, message_counter)`. |
| Subscribe | `<prefix>/errors` | `POST /<errors_endpoint>` | Validates sensor error codes (`IMU_INIT_FAILED`, `IMU_READ_FAILED`, `IMU_DISCONNECTED`); deduplicates by `(boot_counter, message_counter)`. |
| Subscribe | `<prefix>/config/ack` | `POST /<configs_endpoint>` | Validates `ok`/`error` acknowledgements; deduplicates by `request_id`. |
| Publish | `<prefix>/config` | — | Publishes UTC time sync on broker connect when `sync_time_on_connect = true`. |

## Configuration

### `config.ini`

Edit [`config/config.ini`](config/config.ini) to configure MQTT, storage, and
timing settings. Docker Compose mounts this file read-only into the container.

| Section | Key | Default | Description |
| --- | --- | --- | --- |
| `[mqtt]` | `host` | *(required)* | MQTT broker hostname (e.g. `mosquitto`). |
| `[mqtt]` | `port` | *(required)* | MQTT broker port (`1`–`65535`, e.g. `1883`). |
| `[mqtt]` | `topic_prefix` | *(required)* | Sensor topic prefix (`sensors/v1/<device_id>/<sensor_type>/<sensor_id>`). |
| `[mqtt]` | `keepalive_seconds` | `30` | MQTT keepalive interval in seconds. |
| `[mqtt]` | `reconnect_min_delay` | `1` | Minimum reconnect backoff delay in seconds. |
| `[mqtt]` | `reconnect_max_delay` | `30` | Maximum reconnect backoff delay in seconds. |
| `[storage]` | `url` | *(required)* | Base URL of the PostgREST API (e.g. `http://postgrest:3000`). |
| `[storage]` | `timeout_seconds` | `5.0` | HTTP request timeout in seconds. |
| `[storage]` | `devices_endpoint` | `device` | PostgREST endpoint used to look up / auto-register devices. |
| `[storage]` | `sensors_endpoint` | `sensor` | PostgREST endpoint used to look up / auto-register sensors. |
| `[storage]` | `measurements_endpoint` | `measurement` | PostgREST endpoint for measurements. |
| `[storage]` | `errors_endpoint` | `error` | PostgREST endpoint for sensor errors. |
| `[storage]` | `configs_endpoint` | `config` | PostgREST endpoint for config acknowledgements. |
| `[timing]` | `sync_time_on_connect` | `true` | Send current UTC time to `<prefix>/config` upon broker (re)connect. |

### Environment Variables

Credentials are read exclusively from environment variables (never stored in
`config.ini`). Docker Compose can pass them via the repository root's `.env`
file.

| Variable | Description |
| --- | --- |
| `INGESTION_CONFIG` | Optional path to an alternative `config.ini` file (defaults to `src/ingestion-service/config/config.ini`). |
| `LOG_LEVEL` | Optional Python log level (defaults to `INFO`, e.g. `DEBUG`, `WARNING`). |
| `MQTT_USERNAME` | Optional MQTT broker username. |
| `MQTT_PASSWORD` | Optional MQTT broker password. |
| `POSTGREST_AUTH_TOKEN` | Bearer token required for database writes. Generate with `uv run database/issue_token.py` from the repository root. |
| `STORAGE_AUTH_TOKEN` | Fallback Bearer token if `POSTGREST_AUTH_TOKEN` is unset. |

## Running with Docker Compose

Follow the [initial setup and token renewal instructions](../../README.md#start-docker) first.
All services are started together via the root [`docker-compose.yml`](../../docker-compose.yml).
The image build installs [`requirements.txt`](../../requirements.txt) from the
repository root. Rebuild after changing Python code or dependencies.
`DOCKER_BUILDKIT=0` uses the classic builder so the command also works without
the Buildx plugin:

```bash
DOCKER_BUILDKIT=0 docker compose build
docker compose up -d
```

View logs:

```bash
docker compose logs -f ingestion-service
```

Stop all services:

```bash
docker compose down
```

## Running Locally

Install runtime dependencies (or dev dependencies) and run `src/main.py`:

```bash
pip install -r requirements.txt
python3 src/ingestion-service/src/main.py
```

To use a custom configuration file (for example pointing to `localhost` instead
of container hostnames):

```bash
INGESTION_CONFIG=/path/to/local-config.ini python3 src/ingestion-service/src/main.py
```

## Development & Tests

Install development dependencies from [`requirements-dev.txt`](../../requirements-dev.txt):

```bash
pip install -r requirements-dev.txt
```

Run unit tests:

```bash
python3 -m pytest src/ingestion-service/tests -v
```

Run linting, formatting checks, and type checking (as configured in CI):

```bash
ruff check src/ingestion-service
ruff format --check src/ingestion-service
mypy src/ingestion-service/src src/ingestion-service/tests
```
