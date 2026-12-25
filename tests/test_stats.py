import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from smartwatch.analysis import analyze
from smartwatch.config import Config
from smartwatch.importers import import_file
from smartwatch.journal import save_log
from smartwatch.stats import (
    analyze_interventions,
    build_dataset,
    fit_intervention_models,
    intervention_summaries,
)
from smartwatch.synthetic import generate_synthetic_archive


def _dataset(rows: int = 80) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    time_index = np.arange(rows, dtype=float)
    mask = (time_index >= rows / 2).astype(float)
    sport = (time_index % 3 == 0).astype(float)
    return pd.DataFrame(
        {
            "time_index": time_index,
            "mask_used": mask,
            "sport_done": sport,
            "swimming_done": 0.0,
            "alcohol": 0.0,
            "late_meal": 0.0,
            "weight_kg": 80 + time_index / 100,
            "temperature_c": 10 + time_index / 10,
            "humidity_pct": 50 + time_index / 20,
            "odi3": 3 - 1.5 * mask + 0.002 * time_index + rng.normal(0, 0.05, rows),
            "sleep_quality": 3 + mask + rng.normal(0, 0.05, rows),
        }
    )


def test_intervention_summary_and_robust_model() -> None:
    dataset = _dataset()
    summary = next(
        item for item in intervention_summaries(dataset) if item["exposure"] == "mask_used"
    )
    model = next(
        item
        for item in fit_intervention_models(dataset)
        if item["outcome"] == "odi3" and item["exposure"] == "mask_used"
    )

    assert summary["difference"] < -1
    assert model["n"] == 80
    assert model["coefficient"] < -1
    assert model["p_value"] < 0.05
    assert model["reject_holm_05"] is True
    assert "HC3" in model["warning"]
    assert "pas un effet causal" in model["warning"]


def test_small_sample_is_not_overfitted() -> None:
    dataset = _dataset(rows=10)
    models = fit_intervention_models(dataset)
    assert models
    assert all(model["coefficient"] is None or model["n"] > 10 for model in models)


def test_dataset_joins_nights_logs_and_weather(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    archive = generate_synthetic_archive(tmp_path / "stats.zip", nights=2, scenario="normal")
    import_file(connection, archive, tmp_path / "raw")
    analyze(connection)
    save_log(connection, "2025-01-02", {"mask_used": "on", "sleep_quality": "4"})
    save_log(connection, "2025-01-03", {"sport_done": "on", "sleep_quality": "3"})
    connection.execute(
        """
        INSERT INTO weather_hourly(
            timestamp, temperature_c, humidity_pct, precipitation_mm, pressure_hpa, source
        ) VALUES ('2025-01-01T23:00:00+00:00', 12, 60, 0, 1010, 'test')
        """
    )

    dataset = build_dataset(connection, Config(data_dir=tmp_path, timezone="UTC"))
    report = analyze_interventions(connection, Config(data_dir=tmp_path, timezone="UTC"))

    assert len(dataset) == 2
    assert dataset.iloc[0]["log_date"] == "2025-01-02"
    assert dataset.iloc[0]["mask_used"] == 1
    assert dataset.iloc[0]["weather_coverage"] == 0.125
    assert pd.isna(dataset.iloc[0]["temperature_c"])
    assert pd.isna(dataset.iloc[0]["precipitation_mm"])
    assert pd.isna(dataset.iloc[1]["precipitation_mm"])
    assert report["dataset_rows"] == 2
    assert report["sleep_quality_rows"] == 2
