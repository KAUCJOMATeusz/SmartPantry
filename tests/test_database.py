import json
from pathlib import Path
import sqlite3
import pytest

from database import PantryRepository
from migrate import migrate_from_json


def test_ddl_schema_tables_exist(db_conn: sqlite3.Connection) -> None:
    rows = db_conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
    tables = [dict(r)["name"] for r in rows]

    assert "pantry_shelves" in tables
    assert "food_products" in tables


def test_foreign_keys_constraint_raises(db_conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        with db_conn:
            db_conn.execute(
                "INSERT INTO food_products (shelf_id, name, quantity, unit, exp_date) "
                "VALUES (9999, 'Mleko', 1.0, 'l', '2026-12-31');"
            )


def test_save_and_read_shelf_with_products(repo: PantryRepository) -> None:
    products = [
        {"name": "Makaron", "quantity": 2, "unit": "szt", "exp_date": "2027-03-20"},
        {"name": "Ryż", "quantity": 1.5, "unit": "kg", "exp_date": "2027-08-15"},
    ]
    shelf_id = repo.save_shelf_with_products("Regał Główny", "Spiżarnia", products)

    saved_products = repo.get_products_for_shelf(shelf_id)
    assert len(saved_products) == 2
    assert dict(saved_products[0])["name"] == "Makaron"


def test_cascade_delete_shelf_removes_products(
    db_conn: sqlite3.Connection, repo: PantryRepository
) -> None:
    shelf_id = repo.save_shelf_with_products(
        "Regał",
        "Kuchnia",
        [{"name": "Sól", "quantity": 1, "unit": "kg", "exp_date": "2028-01-01"}],
    )

    with db_conn:
        db_conn.execute("DELETE FROM pantry_shelves WHERE shelf_id = ?;", (shelf_id,))

    count = db_conn.execute(
        "SELECT COUNT(*) FROM food_products WHERE shelf_id = ?;", (shelf_id,)
    ).fetchone()[0]
    assert count == 0


def test_migrate_from_json(db_conn: sqlite3.Connection, tmp_path: Path) -> None:
    tmp_json = tmp_path / "pantry_stock.json"
    data = [
        {
            "product_id": 1,
            "name": "Kawa ziarnista",
            "quantity": 1,
            "unit": "szt",
            "exp_date": "2027-10-28",
            "weight": 400,
        }
    ]
    tmp_json.write_text(json.dumps(data), encoding="utf-8")

    migrated_count = migrate_from_json(db_conn, tmp_json)
    assert migrated_count == 1

def test_shelves_occupancy_report_approx(repo: PantryRepository) -> None:
    repo.save_shelf_with_products(
        "Spiżarnia",
        "Kuchnia",
        [
            {"name": "Mąka", "quantity": 0.333, "unit": "kg", "exp_date": "2027-01-01"},
            {"name": "Cukier", "quantity": 0.667, "unit": "kg", "exp_date": "2027-01-01"},
        ],
    )
    report = repo.get_shelves_occupancy_report()
    assert report[0]["total_quantity"] == pytest.approx(1.0, rel=1e-6)