"""thou shalt write tests - William Shakespeare"""

import json

from device_simulator.storage import boot_counter

# tmp_path creats a temporary filepath so it can test the funcion.


def test_first_boot_returns_one(tmp_path):
    file = tmp_path / "storage.json"
    result = boot_counter(file)
    assert result == 1


def test_second_boot_returns_two(tmp_path):
    file = tmp_path / "storage.json"

    boot_counter(file)  # inital boot
    result = boot_counter(file)  # second boot

    assert result == 2


def test_file_contains_value(tmp_path):
    file = tmp_path / "storage.json"

    boot_counter(file)

    data = json.loads(file.read_text())
    assert data["boot_counter"] == 1


def test_json_with_faulty_content_starts_at_one(tmp_path):
    file = tmp_path / "storage.json"
    file.write_text("{i should not be here in this file..")

    result = boot_counter(file)

    assert result == 1
