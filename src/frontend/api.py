"""Read recent IMU records through PostgREST, without database credentials."""

import csv
import os
from configparser import ConfigParser
from datetime import UTC, datetime
from io import StringIO
from math import isfinite
from pathlib import Path
from typing import Literal

import requests

config = ConfigParser()
config.read(Path(__file__).with_name("config.ini"))
settings = config["postgrest"]
URL = os.getenv("POSTGREST_URL", settings["url"]).rstrip("/")


def fetch_records(table: Literal["measurement", "error"]) -> list[dict]:
    """return: flattened JSONB data for display."""
    params = {"limit": settings["row_limit"], "order": "error_id.desc"}
    if table == "measurement":
        params["measurement_type"] = "eq.acceleration"
        params["order"] = "timestamp.desc.nullslast,measurement_id.desc"

    response = requests.get(
        f"{URL}/{table}", params=params, timeout=settings.getfloat("timeout_seconds")
    )
    response.raise_for_status()
    records = response.json()
    if not isinstance(records, list):
        raise TypeError("Expected a list of PostgREST records")

    rows = []
    for record in records:
        timestamp = record["timestamp"]
        if timestamp is None and table == "measurement":
            raise ValueError("Measurement timestamp is missing")
        row = {
            "id": record[f"{table}_id"],
            "device_id": record["device_id"],
            "sensor_id": record["sensor_id"],
            "timestamp": (
                datetime.fromisoformat(timestamp)
                .astimezone(UTC)
                .replace(tzinfo=None)
                .isoformat(sep=" ", timespec="milliseconds")
                if timestamp
                else "Not synced"
            ),
            "boot_counter": record["boot_counter"],
            "message_counter": record["message_counter"],
        }
        data = record["data"]
        if not isinstance(data, dict):
            raise TypeError("Expected a JSON object in data")
        if table == "measurement":
            if data.get("unit", "m/s^2") != "m/s^2":
                raise ValueError("Unexpected acceleration unit")
            for field, prefix in (("value", "accel"), ("angular_velocity", "gyro")):
                for axis in "xyz":
                    value = data[field][axis]
                    if type(value) not in (int, float) or not isfinite(value):
                        raise ValueError("Invalid axis value")
                    row[f"{prefix}_{axis}"] = value
        else:
            row.update(code=data["code"], message=data["message"])
        rows.append(row)
    return rows


def measurements_csv(rows: list[dict]) -> str:
    """Export data snapshot to CSV"""
    if not rows:
        return ""
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()
