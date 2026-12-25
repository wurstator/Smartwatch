import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from smartwatch.config import Config
from smartwatch.db import utc_now
from smartwatch.journal import save_log
from smartwatch.stats import (
    EXPOSURES,
    _apply_holm_correction,
    analyze_interventions,
    build_dataset,
    fit_intervention_models,
)


def _insert_feature(
    connection: sqlite3.Connection,
    start: datetime,
    end: datetime,
    quality: str = "good",
) -> None:
    connection.execute(
        """
        INSERT OR IGNORE INTO analysis_runs(id, created_at, method_version, params_json)
        VALUES (1, ?, 'validation', '{}')
        """,
        (utc_now(),),
    )
    features = {
        "night_start": start.isoformat(),
        "night_end": end.isoformat(),
        "spo2_quality": quality,
        "odi3": 1.0,
        "spo2_min": 90.0,
        "spo2_t90_pct": 2.0,
        "wakeups": 2,
    }
    connection.execute(
        """
        INSERT INTO night_features(run_id, night_start, features_json, created_at)
        VALUES (1, ?, ?, ?)
        """,
        (start.isoformat(), json.dumps(features), utc_now()),
    )


def _insert_weather(
    connection: sqlite3.Connection, timestamp: datetime, temperature: float, precipitation: float
) -> None:
    connection.execute(
        """
        INSERT INTO weather_hourly(
            timestamp, temperature_c, humidity_pct, precipitation_mm, pressure_hpa, source
        ) VALUES (?, ?, 50, ?, 1010, 'validation')
        """,
        (timestamp.isoformat(), temperature, precipitation),
    )


def test_weather_aggregates_require_minimum_coverage(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC)
    _insert_feature(connection, start, start + timedelta(hours=8))
    _insert_weather(connection, start + timedelta(hours=1), 12, 1)

    row = build_dataset(connection, Config(data_dir=tmp_path, timezone="UTC")).iloc[0]

    assert row["weather_coverage"] == 0.125
    assert pd.isna(row["temperature_c"])
    assert pd.isna(row["precipitation_mm"])
    assert pd.isna(row["mask_used"])


def test_full_weather_coverage_aggregates_correctly(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC)
    _insert_feature(connection, start, start + timedelta(hours=8))
    for hour in range(8):
        _insert_weather(connection, start + timedelta(hours=hour), 10 + hour, 1)

    row = build_dataset(connection, Config(data_dir=tmp_path, timezone="UTC")).iloc[0]

    assert row["weather_coverage"] == 1
    assert row["weather_hours"] == 8
    assert row["temperature_c"] == 13.5
    assert row["precipitation_mm"] == 8


def test_subject_sleep_quality_is_not_filtered_by_spo2_quality(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    first_start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC)
    second_start = first_start + timedelta(days=1)
    _insert_feature(connection, first_start, first_start + timedelta(hours=8), "good")
    _insert_feature(connection, second_start, second_start + timedelta(hours=8), "low")
    save_log(connection, "2025-01-02", {"sleep_quality": "3"})
    save_log(connection, "2025-01-03", {"mask_used": "on", "sleep_quality": "4"})

    report = analyze_interventions(connection, Config(data_dir=tmp_path, timezone="UTC"))
    summary = next(
        item
        for item in report["summaries"]
        if item["outcome"] == "sleep_quality" and item["exposure"] == "mask_used"
    )

    assert report["sleep_quality_rows"] == 2
    assert summary["n"] == 2


def _model_dataset(seed: int, rows: int = 80, effect: float = -1.5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    time_index = np.arange(rows, dtype=float)
    mask = (time_index >= rows / 2).astype(float)
    return pd.DataFrame(
        {
            "time_index": time_index,
            "mask_used": mask,
            "sport_done": 0.0,
            "swimming_done": 0.0,
            "alcohol": 0.0,
            "late_meal": 0.0,
            "weight_kg": 80 + rng.normal(0, 1, rows),
            "temperature_c": 10 + rng.normal(0, 2, rows),
            "humidity_pct": 50 + rng.normal(0, 5, rows),
            "odi3": 3 + effect * mask + 0.002 * time_index + rng.normal(0, 0.05, rows),
            "sleep_quality": 3 + mask + rng.normal(0, 0.05, rows),
        }
    )


def test_holm_correction_is_applied_to_model_p_values() -> None:
    models = fit_intervention_models(_model_dataset(seed=42))
    model = next(
        item for item in models if item["outcome"] == "odi3" and item["exposure"] == "mask_used"
    )

    assert model["p_value_holm"] >= model["p_value"]
    assert model["reject_holm_05"] is True


def test_time_trend_is_not_misread_as_mask_effect() -> None:
    dataset = _model_dataset(seed=7, rows=100, effect=0)
    dataset["odi3"] = 0.1 * dataset["time_index"] + np.random.default_rng(99).normal(
        0, 0.01, len(dataset)
    )
    model = next(
        item
        for item in fit_intervention_models(dataset)
        if item["outcome"] == "odi3" and item["exposure"] == "mask_used"
    )

    assert abs(model["coefficient"]) < 0.25


def test_holm_correction_matches_hand_calculation() -> None:
    results = [{"p_value": 0.04}, {"p_value": 0.01}, {"p_value": 0.04}]

    _apply_holm_correction(results)

    assert [result["p_value_holm"] for result in results] == pytest.approx([0.08, 0.03, 0.08])
    assert [result["reject_holm_05"] for result in results] == [False, True, False]


def _null_errors(rng: np.random.Generator, rows: int, autocorrelation: float) -> np.ndarray:
    errors = rng.normal(0, 1, rows)
    for index in range(1, rows):
        errors[index] += autocorrelation * errors[index - 1]
    return errors


def _null_false_positive_counts(
    simulations: int, rows: int, autocorrelation: float = 0.0
) -> tuple[int, int, int, int, int]:
    raw_familywise = holm_familywise = raw_tests = holm_tests = total_tests = 0
    for seed in range(simulations):
        rng = np.random.default_rng(1000 + seed)
        data: dict[str, Any] = {
            "time_index": np.arange(rows, dtype=float),
            "weight_kg": rng.normal(80, 1, rows),
            "temperature_c": rng.normal(10, 2, rows),
            "humidity_pct": rng.normal(50, 5, rows),
            "odi3": 2 + _null_errors(rng, rows, autocorrelation),
            "sleep_quality": 3 + _null_errors(rng, rows, autocorrelation),
        }
        for exposure in EXPOSURES:
            data[exposure] = rng.integers(0, 2, rows).astype(float)
        models = fit_intervention_models(pd.DataFrame(data))
        estimated = [model for model in models if model["p_value"] is not None]
        raw_familywise += int(any(model["p_value"] < 0.05 for model in estimated))
        holm_familywise += int(any(model["p_value_holm"] < 0.05 for model in estimated))
        raw_tests += sum(model["p_value"] < 0.05 for model in estimated)
        holm_tests += sum(model["p_value_holm"] < 0.05 for model in estimated)
        total_tests += len(estimated)
    return raw_familywise, holm_familywise, raw_tests, holm_tests, total_tests


def test_null_simulation_holm_controls_familywise_false_positives() -> None:
    raw_family, holm_family, raw_tests, holm_tests, total_tests = _null_false_positive_counts(
        simulations=100, rows=80
    )

    assert (raw_family, holm_family, raw_tests, holm_tests, total_tests) == (36, 3, 47, 4, 1000)
    assert raw_family > holm_family
    assert raw_tests > holm_tests
    assert holm_family / 100 <= 0.10


def test_autocorrelated_null_simulation_remains_within_exploratory_bounds() -> None:
    raw_family, holm_family, raw_tests, holm_tests, total_tests = _null_false_positive_counts(
        simulations=100, rows=200, autocorrelation=0.5
    )

    assert (raw_family, holm_family, raw_tests, holm_tests, total_tests) == (35, 2, 41, 2, 1000)
    assert raw_family > holm_family
    assert raw_tests > holm_tests
    assert holm_family / 100 <= 0.10
