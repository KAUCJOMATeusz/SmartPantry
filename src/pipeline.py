import queue
import sqlite3
import threading
import time
from datetime import date
from typing import Any, Dict, List


_STOP = object()

VALID_UNITS = {"g", "kg", "ml", "l", "szt"}


class BarcodeScanner(threading.Thread):

    def __init__(
        self,
        inbox: queue.Queue,
        deliveries: List[Dict[str, Any]],
        alerts: queue.Queue,
        scan_delay: float = 0.05,
        put_timeout: float = 0.5,
    ) -> None:
        super().__init__(name="barcode-scanner")
        self._inbox = inbox
        self._deliveries = deliveries
        self._alerts = alerts
        self._scan_delay = scan_delay
        self._put_timeout = put_timeout
        self._stop_event = threading.Event()
        self.produced_count = 0
        self._lock = threading.Lock()

    def run(self) -> None:
        for item in self._deliveries:
            if self._stop_event.is_set():
                break
            time.sleep(self._scan_delay)
            try:
                self._inbox.put(item, timeout=self._put_timeout)
                with self._lock:
                    self.produced_count += 1
            except queue.Full:
                self._alerts.put(
                    f"[SCANNER FULL] Kolejka pełna, odrzucono dostawę: {item.get('name', '?')}"
                )

    def stop(self) -> None:
        self._stop_event.set()


class StockUpdater(threading.Thread):

    def __init__(
        self,
        db_path: str,
        inbox: queue.Queue,
        alerts: queue.Queue,
        batch_size: int = 5,
        flush_every: float = 0.5,
    ) -> None:
        super().__init__(name="stock-updater")
        self._db_path = db_path
        self._inbox = inbox
        self._alerts = alerts
        self._batch_size = batch_size
        self._flush_every = flush_every

        self._lock = threading.Lock()
        self._errors = 0
        self._saved_count = 0

    @property
    def errors(self) -> int:
        with self._lock:
            return self._errors

    @property
    def saved_count(self) -> int:
        with self._lock:
            return self._saved_count

    def _validate_item(self, item: Dict[str, Any]) -> tuple:

        if not isinstance(item, dict):
            raise ValueError("Element dostawy musi być słownikiem.")

        name = str(item.get("name", "")).strip()
        if not name:
            raise ValueError("Brak nazwy produktu.")

        quantity = float(item.get("quantity", 0))
        if quantity <= 0:
            raise ValueError(f"Ilość musi być > 0 (otrzymano: {quantity}).")

        unit = str(item.get("unit", "szt")).strip()
        if unit not in VALID_UNITS:
            raise ValueError(f"Nieznana jednostka: {unit}")

        exp_date_str = str(item.get("exp_date", "")).strip()
        date.fromisoformat(exp_date_str)

        shelf_id = int(item.get("shelf_id", 1))
        p_type = str(item.get("type", "dry"))
        weight = float(item.get("weight", 0.0))
        storage_temp = item.get("storage_temp")
        max_humidity = item.get("max_humidity")

        return (
            shelf_id,
            name,
            quantity,
            unit,
            exp_date_str,
            p_type,
            weight,
            storage_temp,
            max_humidity,
        )

    def _ensure_default_shelf(self, conn: sqlite3.Connection) -> None:
        with conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO pantry_shelves (shelf_id, shelf_name, location)
                VALUES (1, 'Spiżarnia Główna', 'Kuchnia');
                """
            )

    def _flush(self, conn: sqlite3.Connection, batch: List[tuple]) -> None:
        if not batch:
            return
        with conn:
            conn.executemany(
                """
                INSERT INTO food_products (
                    shelf_id, name, quantity, unit, exp_date,
                    type, weight, storage_temp, max_humidity
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                batch,
            )
        with self._lock:
            self._saved_count += len(batch)
        batch.clear()

    def run(self) -> None:

        conn = sqlite3.connect(self._db_path, timeout=5.0)
        conn.execute("PRAGMA foreign_keys = ON;")
        self._ensure_default_shelf(conn)

        batch: List[tuple] = []
        try:
            while True:
                try:
                    item = self._inbox.get(timeout=self._flush_every)
                except queue.Empty:

                    if batch:
                        self._flush(conn, batch)
                    continue

                try:
                    if item is _STOP:
                        break

                    validated_row = self._validate_item(item)
                    batch.append(validated_row)

                    if len(batch) >= self._batch_size:
                        self._flush(conn, batch)

                except Exception as exc:

                    with self._lock:
                        self._errors += 1
                    self._alerts.put(f"[BŁĄD WALIDACJI] Odrzucono {item!r}: {exc}")
                finally:

                    self._inbox.task_done()

            self._flush(conn, batch)
        finally:
            conn.close()

