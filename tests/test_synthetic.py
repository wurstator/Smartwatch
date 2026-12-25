import csv
import io
import zipfile
from pathlib import Path

from smartwatch.synthetic import generate_synthetic_archive


def test_generator_is_reproducible(tmp_path: Path) -> None:
    first = generate_synthetic_archive(tmp_path / "first.zip", nights=2, seed=123)
    second = generate_synthetic_archive(tmp_path / "second.zip", nights=2, seed=123)

    with zipfile.ZipFile(first) as first_zip, zipfile.ZipFile(second) as second_zip:
        assert first_zip.namelist() == second_zip.namelist()
        for name in first_zip.namelist():
            assert first_zip.read(name) == second_zip.read(name)


def test_missing_scenario_contains_gaps(tmp_path: Path) -> None:
    archive = generate_synthetic_archive(tmp_path / "missing.zip", nights=2, scenario="missing")

    with zipfile.ZipFile(archive) as bundle:
        content = bundle.read("raw_spo2_auto_spo2.csv").decode()
    rows = list(csv.DictReader(io.StringIO(content)))
    value_count = sum(len(row["value"].split(",")) for row in rows)
    assert value_count < 2 * 8 * 60
