import csv
import io
import json
import math
import random
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

Scenario = Literal["normal", "desaturation", "artifacts", "missing", "mixed"]


def _csv_text(header: list[str], rows: list[list[object]]) -> bytes:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue().encode()


def _raw_csv(samples: list[tuple[datetime, float]]) -> bytes:
    rows: list[list[object]] = []
    for offset in range(0, len(samples), 60):
        chunk = samples[offset : offset + 60]
        rows.append(
            [
                chunk[0][0].isoformat(),
                json.dumps([60] * len(chunk)),
                json.dumps([round(value, 2) for _, value in chunk]),
            ]
        )
    return _csv_text(["start", "duration", "value"], rows)


def generate_synthetic_archive(
    output: Path,
    nights: int = 14,
    scenario: Scenario = "mixed",
    seed: int = 42,
    start_date: datetime | None = None,
) -> Path:
    if nights < 1:
        raise ValueError("nights must be positive")
    rng = random.Random(seed)
    start = start_date or datetime(2025, 1, 1, 22, 30, tzinfo=UTC)
    sleep_rows: list[list[object]] = []
    spo2_samples: list[tuple[datetime, float]] = []
    hr_samples: list[tuple[datetime, float]] = []
    state_samples: list[tuple[datetime, float]] = []
    weight_rows: list[list[object]] = []
    activity_rows: list[list[object]] = []

    for night_index in range(nights):
        night_start = start + timedelta(days=night_index)
        night_end = night_start + timedelta(hours=8)
        has_desaturation = scenario == "desaturation" or (
            scenario == "mixed" and night_index >= 7 and night_index % 3 == 1
        )
        event_minutes = {120, 121, 122, 123, 124, 125, 126, 127, 300, 301, 302, 303, 304}
        sleep_rows.append(
            [
                night_start.isoformat(),
                night_end.isoformat(),
                14400,
                5400,
                5400,
                1800,
                2 + night_index % 3,
                600,
                0,
                0,
                0,
                round(60 + rng.gauss(0, 2), 1),
                48,
                82,
                "",
            ]
        )
        for minute in range(8 * 60):
            timestamp = night_start + timedelta(minutes=minute)
            if scenario == "missing" and night_index % 2 == 1 and minute % 10 < 7:
                continue
            desaturation = 0.0
            if has_desaturation and minute in event_minutes:
                desaturation = (3, 4, 5, 7, 8, 7, 5, 3)[minute % 8]
            spo2 = 96 + rng.gauss(0, 0.35) - desaturation
            heart_rate = 60 + 2 * math.sin(minute / 45) + rng.gauss(0, 1.5)
            if desaturation:
                heart_rate += 8
            if scenario == "artifacts" and rng.random() < 0.02:
                spo2 = rng.choice((20.0, 110.0))
            spo2_samples.append((timestamp, spo2))
            hr_samples.append((timestamp, heart_rate))
            state = 0 if minute < 15 or minute >= 465 else 1
            if 60 <= minute < 180:
                state = 2
            elif 240 <= minute < 330:
                state = 3
            state_samples.append((timestamp, float(state)))
        if night_index % 7 == 0:
            weight_rows.append(
                [(night_start + timedelta(hours=9)).isoformat(), 80 + night_index / 10, ""]
            )
        activity_rows.append(
            [(night_start + timedelta(hours=12)).isoformat(), 6000 + night_index * 100, 4.2, 3, 250]
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "sleep.csv",
            _csv_text(
                [
                    "from",
                    "to",
                    "light (s)",
                    "deep (s)",
                    "rem (s)",
                    "awake (s)",
                    "wake up",
                    "Duration to sleep (s)",
                    "Duration to wake up (s)",
                    "Snoring (s)",
                    "Snoring episodes",
                    "Average heart rate",
                    "Heart rate (min)",
                    "Heart rate (max)",
                    "Night events",
                ],
                sleep_rows,
            ),
        )
        archive.writestr("raw_spo2_auto_spo2.csv", _raw_csv(spo2_samples))
        archive.writestr("raw_hr_hr.csv", _raw_csv(hr_samples))
        archive.writestr("raw_tracker_sleep-state.csv", _raw_csv(state_samples))
        archive.writestr("weight.csv", _csv_text(["Date", "Weight (kg)", "Comment"], weight_rows))
        archive.writestr(
            "activity.csv",
            _csv_text(["Date", "Steps", "Distance", "Elevation", "Active calories"], activity_rows),
        )
    return output
