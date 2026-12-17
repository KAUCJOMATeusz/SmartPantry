import sqlite3
from pathlib import Path
import pytest
from menager import PantryStockManager
from models import DryProduct, PerishableProduct


def test_manager_add_and_read_products(db_conn: sqlite3.Connection) -> None:
    mgr = PantryStockManager(db_conn)
    jogurt = PerishableProduct(1, "Jogurt", 4, "szt", expiry_days=3, exp_date="2027-05-01", storage_temp=3.5)
    ryz = DryProduct(2, "Ryż", 2, "kg", expiry_days=200, exp_date="2028-01-01", max_humidity=45)

    mgr.add_product(jogurt)
    mgr.add_product(ryz)

    produkty = mgr.products
    assert len(produkty) == 2
    assert isinstance(produkty[0], PerishableProduct)
    assert isinstance(produkty[1], DryProduct)
    assert produkty[0].storage_temp == 3.5
    assert produkty[1].max_humidity == 45


def test_manager_priority_list_order(db_conn: sqlite3.Connection) -> None:
    mgr = PantryStockManager(db_conn)
    makaron = DryProduct(1, "Makaron", 3, "kg", exp_date="2028-05-05", max_humidity=50)
    mleko = PerishableProduct(2, "Mleko", 2, "l", exp_date="2026-01-01", storage_temp=2.0)

    mgr.add_product(makaron)
    mgr.add_product(mleko)

    priorytety = mgr.get_priority_list()
    assert len(priorytety) == 2
    assert priorytety[0].name == "Mleko"
    assert priorytety[1].name == "Makaron"


def test_manager_next_id_increments(db_conn: sqlite3.Connection) -> None:
    mgr = PantryStockManager(db_conn)
    assert mgr.next_id() == 1

    mgr.add_product(DryProduct(1, "Kawa", 1, "szt", exp_date="2027-10-10"))
    assert mgr.next_id() == 2


def test_manager_add_invalid_object_raises(db_conn: sqlite3.Connection) -> None:
    mgr = PantryStockManager(db_conn)
    with pytest.raises(TypeError, match="FoodProduct"):
        mgr.add_product("To nie jest produkt")  # type: ignore


def test_manager_export_shopping_list_csv(db_conn: sqlite3.Connection, tmp_path: Path) -> None:
    mgr = PantryStockManager(db_conn)
    mgr.add_product(DryProduct(1, "Cukier", 2, "kg", exp_date="2028-01-01"))

    csv_file = tmp_path / "exports" / "shopping_list.csv"
    exported_count = mgr.export_shopping_list(csv_file)

    assert exported_count == 0
    assert csv_file.exists()
    content = csv_file.read_text(encoding="utf-8")
    assert "Lista brakujących produktów" in content
