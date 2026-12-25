import sqlite3
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import statsmodels.api as sm

from smartwatch.analysis import get_features
from smartwatch.config import Config
from smartwatch.settings import get_settings

EXPOSURES = ("mask_used", "sport_done", "swimming_done", "alcohol", "late_meal")
OUTCOMES = ("odi3", "sleep_quality")
CONFOUNDERS = ("weight_kg", "temperature_c", "humidity_pct", *EXPOSURES)
MIN_WEATHER_COVERAGE = 0.5


def _mean(values: list[float]) -> float | None:
    clean = [value for value in values if np.isfinite(value)]
    return float(np.mean(clean)) if clean else None


def build_dataset(connection: sqlite3.Connection, config: Config) -> pd.DataFrame:
    settings = get_settings(connection, config)
    timezone = ZoneInfo(settings["timezone"])
    logs = {
        row["log_date"]: dict(row)
        for row in connection.execute("SELECT * FROM daily_logs").fetchall()
    }
    weather = [
        (datetime.fromisoformat(row["timestamp"]), dict(row))
        for row in connection.execute("SELECT * FROM weather_hourly").fetchall()
    ]
    rows: list[dict[str, Any]] = []
    for index, feature in enumerate(get_features(connection)):
        start = datetime.fromisoformat(str(feature["night_start"]))
        end = datetime.fromisoformat(str(feature["night_end"]))
        log_date = end.astimezone(timezone).date().isoformat()
        log = logs.get(log_date, {})
        night_weather = [row for timestamp, row in weather if start <= timestamp < end]
        precipitation_values = [
            float(item["precipitation_mm"])
            for item in night_weather
            if item["precipitation_mm"] is not None
        ]
        weather_hours = len(night_weather)
        expected_weather_hours = (end - start).total_seconds() / 3600
        weather_coverage = (
            weather_hours / expected_weather_hours if expected_weather_hours > 0 else 0.0
        )
        has_weather_coverage = weather_coverage >= MIN_WEATHER_COVERAGE
        row: dict[str, Any] = {
            "night_start": feature["night_start"],
            "log_date": log_date,
            "time_index": index,
            "spo2_quality": feature["spo2_quality"],
            "odi3": feature["odi3"],
            "spo2_min": feature["spo2_min"],
            "spo2_t90_pct": feature["spo2_t90_pct"],
            "wakeups": feature["wakeups"],
            "weather_hours": weather_hours,
            "weather_coverage": weather_coverage,
            "temperature_c": (
                _mean(
                    [
                        float(item["temperature_c"])
                        for item in night_weather
                        if item["temperature_c"] is not None
                    ]
                )
                if has_weather_coverage
                else None
            ),
            "humidity_pct": (
                _mean(
                    [
                        float(item["humidity_pct"])
                        for item in night_weather
                        if item["humidity_pct"] is not None
                    ]
                )
                if has_weather_coverage
                else None
            ),
            "precipitation_mm": (
                sum(precipitation_values) if has_weather_coverage and precipitation_values else None
            ),
        }
        for column in (*EXPOSURES, "mask_hours", "weight_kg", "sleep_quality"):
            row[column] = log.get(column)
        rows.append(row)
    return pd.DataFrame(rows)


def intervention_summaries(dataset: pd.DataFrame, outcome: str = "odi3") -> list[dict[str, Any]]:
    summaries = []
    for exposure in EXPOSURES:
        if outcome not in dataset or exposure not in dataset:
            continue
        valid = dataset[[outcome, exposure]].dropna()
        groups = valid.groupby(exposure)[outcome].agg(["count", "mean"])
        if 0 not in groups.index or 1 not in groups.index:
            continue
        unexposed_count = int(groups.loc[0, "count"])
        exposed_count = int(groups.loc[1, "count"])
        unexposed_mean = float(groups.loc[0, "mean"])
        exposed_mean = float(groups.loc[1, "mean"])
        warning = None
        if len(valid) < 30 or min(unexposed_count, exposed_count) < 5:
            warning = "Échantillon insuffisant : comparaison descriptive seulement."
        summaries.append(
            {
                "outcome": outcome,
                "exposure": exposure,
                "n": len(valid),
                "unexposed_count": unexposed_count,
                "exposed_count": exposed_count,
                "unexposed_mean": unexposed_mean,
                "exposed_mean": exposed_mean,
                "difference": exposed_mean - unexposed_mean,
                "warning": warning,
            }
        )
    return summaries


def _apply_holm_correction(results: list[dict[str, Any]]) -> None:
    estimated = sorted(
        (
            result
            for result in results
            if isinstance(result["p_value"], int | float) and np.isfinite(result["p_value"])
        ),
        key=lambda result: float(result["p_value"]),
    )
    family_size = len(estimated)
    running_max = 0.0
    for rank, result in enumerate(estimated):
        adjusted = min(1.0, (family_size - rank) * float(result["p_value"]))
        running_max = max(running_max, adjusted)
        result["p_value_holm"] = running_max
        result["reject_holm_05"] = running_max <= 0.05


def fit_intervention_models(
    dataset: pd.DataFrame, outcomes: tuple[str, ...] = OUTCOMES
) -> list[dict[str, Any]]:
    results = []
    for outcome in outcomes:
        for exposure in EXPOSURES:
            if outcome not in dataset or exposure not in dataset:
                continue
            columns = [outcome, exposure, "time_index"]
            columns.extend(
                column
                for column in CONFOUNDERS
                if column != exposure and column in dataset and dataset[column].nunique() > 1
            )
            columns = list(dict.fromkeys(columns))
            valid = dataset[columns].dropna()
            if valid[exposure].nunique() < 2:
                continue
            result: dict[str, Any] = {
                "outcome": outcome,
                "exposure": exposure,
                "n": len(valid),
                "coefficient": None,
                "p_value": None,
                "p_value_holm": None,
                "reject_holm_05": None,
                "ci_low": None,
                "ci_high": None,
                "warning": None,
            }
            predictors = [exposure, "time_index"]
            current = sm.add_constant(valid[predictors].astype(float), has_constant="add")
            current_rank = np.linalg.matrix_rank(current.to_numpy())
            for candidate in columns:
                if candidate in {outcome, *predictors}:
                    continue
                trial = sm.add_constant(
                    valid[[*predictors, candidate]].astype(float), has_constant="add"
                )
                trial_rank = np.linalg.matrix_rank(trial.to_numpy())
                if trial_rank > current_rank:
                    predictors.append(candidate)
                    current = trial
                    current_rank = trial_rank
            x = sm.add_constant(valid[predictors].astype(float), has_constant="add")
            y = valid[outcome].astype(float)
            if len(valid) < 30 or len(valid) <= x.shape[1] + 2:
                result["warning"] = (
                    "Moins de 30 lignes ou covariables trop nombreuses : modèle non estimé."
                )
                results.append(result)
                continue
            if np.linalg.matrix_rank(x.to_numpy()) < x.shape[1]:
                result["warning"] = "Covariables colinéaires : modèle non estimé."
                results.append(result)
                continue
            try:
                model = sm.OLS(y, x).fit(cov_type="HC3", use_t=True)
            except (ValueError, np.linalg.LinAlgError) as error:
                result["warning"] = f"Modèle non estimable : {error}"
                results.append(result)
                continue
            interval = model.conf_int().loc[exposure]
            result.update(
                {
                    "coefficient": float(model.params[exposure]),
                    "p_value": float(model.pvalues[exposure]),
                    "ci_low": float(interval.iloc[0]),
                    "ci_high": float(interval.iloc[1]),
                    "warning": (
                        "Association exploratoire avec erreurs HC3 et distribution de Student, "
                        "pas un effet causal."
                    ),
                }
            )
            results.append(result)
    _apply_holm_correction(results)
    return results


def analyze_interventions(connection: sqlite3.Connection, config: Config) -> dict[str, Any]:
    dataset = build_dataset(connection, config)
    good_quality = dataset[dataset["spo2_quality"] == "good"] if not dataset.empty else dataset
    summaries = [
        *intervention_summaries(good_quality, "odi3"),
        *intervention_summaries(dataset, "sleep_quality"),
    ]
    models = [
        *fit_intervention_models(good_quality, ("odi3",)),
        *fit_intervention_models(dataset, ("sleep_quality",)),
    ]
    _apply_holm_correction(models)
    return {
        "dataset_rows": len(dataset),
        "analyzed_rows": len(good_quality),
        "sleep_quality_rows": len(dataset),
        "summaries": summaries,
        "models": models,
    }
