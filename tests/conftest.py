import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from smartwatch.db import connect, init_db


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database_path = tmp_path / "test.db"
    init_db(database_path)
    with connect(database_path) as db:
        yield db
