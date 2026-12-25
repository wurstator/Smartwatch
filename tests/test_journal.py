import sqlite3

import pytest

from smartwatch.journal import get_log, save_log


def test_journal_round_trip(connection: sqlite3.Connection) -> None:
    save_log(
        connection,
        "2025-01-02",
        {
            "sport_done": "on",
            "sport_type": "Pompes",
            "sport_reps": "20",
            "sport_duration_min": "10.5",
            "swimming_done": "on",
            "swimming_duration_min": "30",
            "meals_text": "Trois brocolis et un Big Mac",
            "medication_text": "Médicament A 10 mg à 20h, pris",
            "weight_kg": "80.2",
            "mask_used": "on",
            "mask_hours": "7.5",
            "sleep_quality": "4",
            "notes": "Bonne nuit",
        },
    )

    log = get_log(connection, "2025-01-02")
    assert log["sport_done"] == 1
    assert log["sport_reps"] == 20
    assert log["swimming_duration_min"] == 30
    assert log["mask_hours"] == 7.5
    assert log["sleep_quality"] == 4
    assert log["meals_text"] == "Trois brocolis et un Big Mac"


def test_journal_validation(connection: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="between 1 and 5"):
        save_log(connection, "2025-01-02", {"sleep_quality": "6"})
    with pytest.raises(ValueError):
        save_log(connection, "not-a-date", {})


def test_empty_journal_has_defaults(connection: sqlite3.Connection) -> None:
    log = get_log(connection, "2025-01-02")
    assert log["log_date"] == "2025-01-02"
    assert log["mask_used"] == 0
    assert log["sleep_quality"] is None
