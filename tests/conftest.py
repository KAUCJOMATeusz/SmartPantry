from pathlib import Path
import sqlite3
import pytest

from database import PantryRepository, get_connection


@pytest.fixture
def db_path(tmp_path: Path):
    path = tmp_path / "test_smartpantry.db"
    conn = get_connection(str(path))
    try:
        PantryRepository(conn)
    finally:
        conn.close()

    yield path

    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{path}{suffix}")
        if candidate.exists():
            candidate.unlink(missing_ok=True)


@pytest.fixture
def db_conn(db_path: Path):
    conn = get_connection(str(db_path))
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def repo(db_conn: sqlite3.Connection) -> PantryRepository:
    return PantryRepository(db_conn)