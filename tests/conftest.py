import sqlite3
from pathlib import Path
import pytest
from database import get_connection, PantryRepository


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "test_smartpantry.db"
    conn = get_connection(str(path))
    PantryRepository(conn)
    conn.close()
    return path


@pytest.fixture
def db_conn(db_path: Path):
    conn = get_connection(str(db_path))
    yield conn
    conn.close()


@pytest.fixture
def repo(db_conn: sqlite3.Connection) -> PantryRepository:
    return PantryRepository(db_conn)