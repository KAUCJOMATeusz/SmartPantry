import queue
import sqlite3
import threading
from datetime import date
from typing import Any, Dict, List, Optional

from worker import ExpiryMonitorWorker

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
        self._lock = threading.Lock()
        self._produced_count = 0

    @property
    def produced_count(self) -> int:
        with self._lock:
            return self._produced_count

    def run(self) -> None:
        for item in self._deliveries:
            if self._stop_event.is_set():
                break
            if self._scan_delay > 0 and self._stop_event.wait(timeout=self._scan_delay):
                break
            try:
                self._inbox.put(item, timeout=self._put_timeout)
                with self._lock:
                    self._produced_count += 1
            except queue.Full:
                name = item.get("name", "?") if isinstance(item, dict) else "?"
                self._alerts.put(
                    f"Kolejka pełna, odrzucono dostawę: {name}"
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
        self._batch_size = max(1, batch_size)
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

    def _validate_item(self, item: Any) -> tuple:
        if not isinstance(item, dict):
            raise ValueError("Element dostawy musi być słownikiem.")

        raw_name = item.get("name")
        if raw_name is None or not str(raw_name).strip():
            raise ValueError("Brak nazwy produktu.")
        name = str(raw_name).strip()

        raw_qty = item.get("quantity")
        if raw_qty is None:
            raise ValueError("Brak ilości produktu.")
        quantity = float(raw_qty)
        if quantity <= 0:
            raise ValueError(f"Ilość musi być > 0 (otrzymano: {quantity}).")

        raw_unit = item.get("unit", "szt")
        unit = str("szt" if raw_unit is None else raw_unit).strip()
        if unit not in VALID_UNITS:
            raise ValueError(f"Nieznana jednostka: {unit}")

        raw_exp = item.get("exp_date")
        if raw_exp is None:
            raise ValueError("Brak daty ważności.")
        exp_date_str = str(raw_exp).strip()
        date.fromisoformat(exp_date_str)

        raw_shelf = item.get("shelf_id", 1)
        shelf_id = int(1 if raw_shelf is None else raw_shelf)

        raw_type = item.get("type", "dry")
        p_type = str("dry" if raw_type is None else raw_type).strip()

        raw_weight = item.get("weight", 0.0)
        weight = float(0.0 if raw_weight is None else raw_weight)

        storage_temp = item.get("storage_temp")
        if storage_temp is not None:
            storage_temp = float(storage_temp)

        max_humidity = item.get("max_humidity")
        if max_humidity is not None:
            max_humidity = float(max_humidity)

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
        count = len(batch)
        with self._lock:
            self._saved_count += count
        batch.clear()

    def run(self) -> None:
        conn = sqlite3.connect(self._db_path, timeout=5.0)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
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
                        err_num = self._errors
                    self._alerts.put(f"[BŁĄD #{err_num} OD STARTU] Odrzucono {item!r}: {exc}")
                finally:
                    self._inbox.task_done()

            self._flush(conn, batch)
        finally:
            conn.close()


class SmartPantryPipeline:

    def __init__(
        self,
        db_path: str,
        queue_maxsize: int = 10,
        batch_size: int = 5,
        flush_every: float = 0.3,
        monitor_interval: float = 2.0,
    ) -> None:
        self.db_path = db_path
        self.inbox: queue.Queue[Any] = queue.Queue(maxsize=queue_maxsize)
        self.alerts: queue.Queue[str] = queue.Queue()

        self.updater = StockUpdater(
            db_path=db_path,
            inbox=self.inbox,
            alerts=self.alerts,
            batch_size=batch_size,
            flush_every=flush_every,
        )
        self.monitor = ExpiryMonitorWorker(
            db_path=db_path,
            check_interval=monitor_interval,
        )
        self._scanner: Optional[BarcodeScanner] = None
        self._cli_produced = 0
        self._lock = threading.Lock()

    def start(
        self,
        scanner_deliveries: Optional[List[Dict[str, Any]]] = None,
        scan_delay: float = 0.05,
    ) -> None:
        self.updater.start()
        self.monitor.start()
        if scanner_deliveries is not None:
            self._scanner = BarcodeScanner(
                inbox=self.inbox,
                deliveries=scanner_deliveries,
                alerts=self.alerts,
                scan_delay=scan_delay,
            )
            self._scanner.start()

    def submit_from_cli(self, product_data: Dict[str, Any], timeout: float = 0.5) -> bool:
        try:
            self.inbox.put(product_data, timeout=timeout)
            with self._lock:
                self._cli_produced += 1
            return True
        except queue.Full:
            self.alerts.put("Bufor dostaw przepełniony! Spróbuj ponownie za chwilę.")
            return False

    def drain_all_alerts(self) -> List[str]:
        messages: List[str] = []
        while True:
            try:
                messages.append(self.alerts.get_nowait())
            except queue.Empty:
                break
        messages.extend(self.monitor.drain_alerts())
        return messages

    def get_balance(self) -> Dict[str, int]:
        scanner_count = self._scanner.produced_count if self._scanner else 0
        with self._lock:
            cli_count = self._cli_produced
        total_produced = scanner_count + cli_count
        return {
            "produced": total_produced,
            "saved": self.updater.saved_count,
            "errors": self.updater.errors,
        }

    def shutdown(self) -> None:
        if self._scanner is not None and self._scanner.is_alive():
            self._scanner.join(timeout=3.0)
            if self._scanner.is_alive():
                self._scanner.stop()
                self._scanner.join(timeout=2.0)

        if self.updater.is_alive():
            self.inbox.put(_STOP)
            self.inbox.join()
            self.updater.join(timeout=5.0)

        self.monitor.stop()