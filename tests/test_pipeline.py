import sqlite3
import threading
from pathlib import Path
from pipeline import SmartPantryPipeline



def test_pipeline_balance_and_db_save(db_path: Path) -> None:
    scanner_items = [
        {"name": "Mleko", "quantity": 2, "unit": "l", "exp_date": "2027-05-10", "type": "perishable", "storage_temp": 3.0},
        {"name": "Makaron", "quantity": 5, "unit": "szt", "exp_date": "2028-02-01", "type": "dry"},
        {"name": "Oliwa", "quantity": 1, "unit": "l", "exp_date": "2027-12-12", "type": "dry"},
    ]

    pipeline = SmartPantryPipeline(db_path=str(db_path), queue_maxsize=10, batch_size=2, flush_every=0.1)
    pipeline.start(scanner_deliveries=scanner_items, scan_delay=0.01)

    assert pipeline.submit_from_cli(
        {"name": "Ser Żółty", "quantity": 0.5, "unit": "kg", "exp_date": "2027-04-01", "type": "perishable", "storage_temp": 4.0}
    )
    assert pipeline.submit_from_cli(
        {"name": "Mąka", "quantity": 1, "unit": "kg", "exp_date": "2027-10-10", "type": "dry"}
    )

    pipeline.shutdown()

    balance = pipeline.get_balance()
    assert balance["produced"] == 5
    assert balance["saved"] == 5
    assert balance["errors"] == 0

    conn = sqlite3.connect(str(db_path))
    db_count = conn.execute("SELECT COUNT(*) FROM food_products;").fetchone()[0]
    conn.close()
    assert db_count == 5



def test_pipeline_invalid_records_resilience(db_path: Path) -> None:
    mixed_items = [
        {"name": "Zła Data", "quantity": 1, "unit": "szt", "exp_date": "2027-13-45", "type": "dry"},
        {"name": "Ujemna Ilość", "quantity": -2, "unit": "kg", "exp_date": "2027-09-01", "type": "dry"},
        {"name": "Poprawny Ryż", "quantity": 2, "unit": "kg", "exp_date": "2028-01-01", "type": "dry"},
    ]

    pipeline = SmartPantryPipeline(db_path=str(db_path), batch_size=2, flush_every=0.1)
    pipeline.start(scanner_deliveries=mixed_items, scan_delay=0.01)
    pipeline.shutdown()

    balance = pipeline.get_balance()
    assert balance["produced"] == 3
    assert balance["saved"] == 1
    assert balance["errors"] == 2

    alerts = pipeline.drain_all_alerts()
    error_alerts = [a for a in alerts if "BŁĄD" in a]
    assert len(error_alerts) == 2



def test_pipeline_queue_full_and_graceful_shutdown(db_path: Path) -> None:
    pipeline = SmartPantryPipeline(db_path=str(db_path), queue_maxsize=1)
    item = {"name": "Woda", "quantity": 6, "unit": "szt", "exp_date": "2028-01-01", "type": "dry"}

    assert pipeline.submit_from_cli(item, timeout=0.05) is True
    assert pipeline.submit_from_cli(item, timeout=0.05) is False

    pipeline.start()
    pipeline.shutdown()

    active_names = {t.name for t in threading.enumerate()}
    assert "stock-updater" not in active_names
    assert "barcode-scanner" not in active_names
    assert "expiry-monitor-worker" not in active_names
