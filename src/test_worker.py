import time
import tempfile
import sqlite3
from pathlib import Path
from worker import ExpiryMonitorWorker


def test_expiry_worker() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = str(Path(tmp_dir) / "test_smartpantry.db")

        conn = sqlite3.connect(db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS food_products (
                product_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                quantity REAL NOT NULL,
                unit TEXT NOT NULL,
                exp_date TEXT NOT NULL
            );
        """)

        conn.execute(
            "INSERT INTO food_products (name, quantity, unit, exp_date) VALUES (?, ?, ?, ?);",
            ("Stare Mleko", 1.0, "l", "2020-01-01")
        )
        conn.commit()
        conn.close()

        worker = ExpiryMonitorWorker(db_path=db_path, check_interval=0.02)

        worker.start()
        assert worker._thread.is_alive(), "Wątek nie uruchomił się poprawnie"
        print("1. Start poprawny")

        time.sleep(0.1)
        alerts = worker.drain_alerts()
        assert len(alerts) > 0, "Brak alertów w kolejce."
        print(f"2. Kolejka powiadomień: odebrano {len(alerts)} alertów.")

        threat_count = worker.get_threatened_count()
        assert threat_count >= 1, "Niepoprawny licznik zagrożeń pod zamkiem Lock!"
        print(f"3. Ochrona stanu: liczba monitorowanych zagrożeń wynosi {threat_count}.")

        start_time = time.time()
        worker.stop()
        elapsed = time.time() - start_time

        assert not worker._thread.is_alive(), "[BŁĄD] Wątek nadal działa po wywołaniu stop()!"
        assert elapsed < 0.5, f"Zbyt wolne zatrzymanie: {elapsed:.3f} s"
        print(f"4. Natychmiastowe zatrzymanie przez Event w czasie {elapsed:.5f} s.")

    print("\nWszystko działa poprawnie")


if __name__ == "__main__":
    test_expiry_worker()