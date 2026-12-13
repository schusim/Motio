"""add stuff to boot-resistant storage"""

import json
from pathlib import Path

from sensor_simulator.settings import BOOT_COUNTER_PATH

path = Path(__file__).parent / BOOT_COUNTER_PATH


def boot_counter(file_path=path):

    # if data is here
    try:
        with open(file_path, "r") as f:
            data = json.load(f)
    except (
        FileNotFoundError,
        json.JSONDecodeError,
    ):  # if file does not existor is broke
        data = {"boot_counter": 0}

    data["boot_counter"] += 1

    # update value in the file
    with open(file_path, "w") as f:
        json.dump(data, f)

    return data["boot_counter"]
