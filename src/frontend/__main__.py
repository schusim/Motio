"""Dashboard for IMU Motion Logger."""

import asyncio
import logging
import os
from pathlib import Path

import requests
from nicegui import run, ui

from frontend.api import fetch_records, measurements_csv

logger = logging.getLogger(__name__)


def axis_card(title: str, icon: str, unit: str) -> list[ui.label]:
    with ui.card().classes("w-full gap-5 p-5 sm:p-6"):
        with ui.row().classes("w-full items-center gap-2"):
            ui.icon(icon, size="22px", color="primary")
            ui.label(title).classes("text-base font-semibold")
            ui.label(unit).classes("ml-auto text-slate-500")
        values = []
        with ui.grid(columns=3).classes("w-full gap-2"):
            for axis, color in zip("XYZ", ("#2563eb", "#078265", "#9747c9")):
                with ui.column().classes("gap-1"):
                    ui.label(axis).style(f"color: {color}").classes("font-bold")
                    values.append(ui.label("--").classes("axis-value font-mono"))
        return values


def history_table(fields: dict[str, str], empty: str) -> ui.table:
    columns = [
        {"name": key, "field": key, "label": label, "align": "left"}
        for key, label in fields.items()
    ]
    table = (
        ui.table(columns=columns, rows=[], pagination=10)
        .props("flat")
        .classes("w-full")
    )
    table.add_slot(
        "body-cell",
        """<q-td :props="props" :class="props.col.name">
            <span class="cell-label">{{ props.col.label }}</span>{{ props.value }}
        </q-td>""",
    )
    with table.add_slot("no-data"):
        ui.icon("inbox", size="24px")
        ui.label(empty)
    return table


@ui.page("/")
def dashboard() -> None:
    async def refresh() -> None:
        refresh_button.disable()
        status.set_text("Loading...")
        try:
            readings, errors = await asyncio.gather(
                run.io_bound(fetch_records, "measurement"),
                run.io_bound(fetch_records, "error"),
            )
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            logger.warning("Could not load IMU data: %s", exc)
            status.set_text("Refresh failed")
            warning.set_visibility(True)
            return
        finally:
            refresh_button.enable()

        warning.set_visibility(False)
        status.set_text("API connected")
        measurements.update_rows(readings)
        events.update_rows(errors)
        export.set_enabled(bool(readings))
        latest = readings[0] if readings else None
        source.set_text(
            f"Device {latest['device_id']} / Sensor {latest['sensor_id']}"
            f"  |  {latest['timestamp']} UTC"
            if latest
            else "No measurements recorded yet"
        )
        for prefix, labels in (("accel", acceleration), ("gyro", angular_velocity)):
            for axis, label in zip("xyz", labels):
                key = f"{prefix}_{axis}"
                label.set_text(f"{latest[key]:.3f}" if latest else "--")

    def download() -> None:
        if measurements.rows:
            ui.download.content(
                measurements_csv(measurements.rows), "imu-measurements.csv", "text/csv"
            )

    # astra make pretty
    ui.colors(primary="#245cdb")
    ui.add_css(Path(__file__).with_name("style.css"))
    with (
        ui.element("header").classes("w-full bg-slate-900 text-white"),
        ui.row().classes("max-w-6xl mx-auto items-center gap-2 px-4 sm:px-8 py-4"),
    ):
        ui.icon("monitor_heart", size="28px").classes("text-cyan-300")
        ui.label("IMU Motion Logger").classes("font-semibold text-base sm:text-lg")
        status = ui.label("Loading...").classes("ml-auto text-xs text-slate-300")

    with ui.column().classes("w-full max-w-6xl mx-auto p-4 sm:p-8 gap-5"):
        with ui.element("div").classes("reading-header w-full"):
            ui.label("Latest reading").classes("text-2xl font-semibold")
            refresh_button = ui.button(
                "Refresh", icon="refresh", on_click=refresh
            ).props("unelevated no-caps")
            source = ui.label().classes("col-span-full text-slate-500")
        warning = ui.label(
            "Could not load data. Check PostgREST and refresh."
            " Any readings shown are from the previous snapshot."
        ).classes("w-full rounded-lg bg-amber-100 p-3 text-amber-900")
        warning.set_visibility(False)

        with ui.element("div").classes("grid w-full gap-5 md:grid-cols-2"):
            acceleration = axis_card("Acceleration", "speed", "m/s\u00b2")
            angular_velocity = axis_card(
                "Angular velocity", "rotate_90_degrees_ccw", "deg/s"
            )

        with ui.card().classes("w-full p-0 gap-0 overflow-hidden"):
            with ui.row().classes(
                "w-full items-center justify-between px-3 py-2 gap-1"
            ):
                with ui.tabs().props("no-caps active-color=primary") as tabs:
                    readings_tab = ui.tab("Measurements")
                    errors_tab = ui.tab("Sensor errors")
                export = (
                    ui.button("Export CSV", icon="download", on_click=download)
                    .props('outline no-caps aria-label="Export CSV"')
                    .classes("export")
                )
                export.disable()
                export.bind_visibility_from(tabs, "value", value="Measurements")
            with ui.tab_panels(tabs, value="Measurements").classes("w-full"):
                with ui.tab_panel(readings_tab).classes("p-0"):
                    measurements = history_table(
                        {
                            "timestamp": "Time (UTC)",
                            **{f"accel_{a}": f"Accel {a.upper()}" for a in "xyz"},
                            **{f"gyro_{a}": f"Gyro {a.upper()}" for a in "xyz"},
                            "boot_counter": "Boot",
                            "message_counter": "Message #",
                        },
                        "No acceleration readings to display",
                    )
                with ui.tab_panel(errors_tab).classes("p-0"):
                    events = history_table(
                        {
                            "timestamp": "Time (UTC)",
                            "code": "Error code",
                            "message": "Description",
                            "boot_counter": "Boot",
                            "message_counter": "Message #",
                        },
                        "No sensor errors to display",
                    )
    ui.timer(0, refresh, once=True)


if __name__ == "__main__":
    ui.run(
        host=os.getenv("GUI_HOST", "127.0.0.1"),
        title="IMU Motion Logger",
        show=False,
        reload=False,
    )
