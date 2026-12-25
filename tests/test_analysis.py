import sqlite3
from pathlib import Path

import pytest

from smartwatch.analysis import AnalysisParams, analyze, get_anomalies, get_features
from smartwatch.importers import import_file
from smartwatch.synthetic import Scenario, generate_synthetic_archive


def _import_synthetic(
    connection: sqlite3.Connection,
    tmp_path: Path,
    nights: int,
    scenario: Scenario,
) -> None:
    archive = generate_synthetic_archive(
        tmp_path / f"{scenario}.zip", nights=nights, scenario=scenario
    )
    import_file(connection, archive, tmp_path / "raw")


def test_personal_baseline_flags_synthetic_desaturation(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    _import_synthetic(connection, tmp_path, nights=10, scenario="mixed")

    run_id = analyze(connection)
    features = get_features(connection, run_id)
    anomalies = get_anomalies(connection, run_id)

    assert len(features) == 10
    assert float(features[7]["odi3"]) > 0
    flagged = [item for item in anomalies if item["night_start"] == features[7]["night_start"]]
    assert "personal_odi3" in {item["kind"] for item in flagged}
    assert all(item["message"] for item in anomalies)


def test_normal_nights_have_good_coverage(connection: sqlite3.Connection, tmp_path: Path) -> None:
    _import_synthetic(connection, tmp_path, nights=8, scenario="normal")

    run_id = analyze(connection)
    features = get_features(connection, run_id)

    assert all(item["spo2_quality"] == "good" for item in features)
    assert all(float(item["spo2_coverage"]) == 1 for item in features)
    assert not [
        item for item in get_anomalies(connection, run_id) if item["kind"] == "data_quality"
    ]


def test_missing_data_creates_quality_warning(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    _import_synthetic(connection, tmp_path, nights=2, scenario="missing")

    run_id = analyze(connection)
    features = get_features(connection, run_id)
    anomalies = get_anomalies(connection, run_id)

    assert features[1]["spo2_quality"] == "low"
    assert any(
        item["kind"] == "data_quality" and item["night_start"] == features[1]["night_start"]
        for item in anomalies
    )


def test_artifacts_are_excluded_from_spo2_features(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    _import_synthetic(connection, tmp_path, nights=1, scenario="artifacts")

    run_id = analyze(connection)
    feature = get_features(connection, run_id)[0]

    assert int(feature["spo2_invalid_samples"]) > 0
    assert float(feature["spo2_min"]) >= 50
    assert float(feature["spo2_max"]) <= 100


def test_sustained_low_spo2_creates_explainable_alert(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    _import_synthetic(connection, tmp_path, nights=1, scenario="normal")
    connection.execute("UPDATE samples SET value = 85 WHERE metric LIKE '%spo2%'")

    run_id = analyze(connection, AnalysisParams(severe_duration_seconds=300))
    anomalies = get_anomalies(connection, run_id)

    alert = next(item for item in anomalies if item["kind"] == "severe_desaturation")
    assert alert["severity"] == "critical"
    assert "professionnel" in str(alert["message"])


def test_low_spo2_periods_separated_by_gap_are_not_continuous(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    _import_synthetic(connection, tmp_path, nights=1, scenario="normal")
    connection.execute("UPDATE samples SET value = 96 WHERE metric LIKE '%spo2%'")
    connection.execute(
        """
        UPDATE samples SET value = 85
        WHERE metric LIKE '%spo2%' AND (
            start_ts < '2025-01-01T22:32:00+00:00'
            OR start_ts >= '2025-01-02T06:28:00+00:00'
        )
        """
    )

    run_id = analyze(connection, AnalysisParams(severe_duration_seconds=300))
    feature = get_features(connection, run_id)[0]

    assert float(feature["severe_spo2_seconds"]) == 120
    assert not [
        item for item in get_anomalies(connection, run_id) if item["kind"] == "severe_desaturation"
    ]


def test_analysis_requires_sleep_nights(connection: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="No sleep nights"):
        analyze(connection)
