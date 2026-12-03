import threading
import queue
import sqlite3
from datetime import datetime
from typing import Dict, List

class ExpiryMonitorWorker:
    def __init__(self, db_path: str, check_interval: float = 2.0) -> None:
        self._db_path = db_path
        self._interval = check_interval
        self._alerts: queue.Queue[str] = queue.Queue()
        self._status: Dict[int, str] = {}
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(
            target=self._monitor_loop,
            name="expiry-monitor-worker"
        )

    def _monitor_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                today_str = datetime.now().strftime("%Y-%m-%d")

                conn = sqlite3.connect(self._db_path, timeout=5.0)
                conn.row_factory = sqlite3.Row

                rows = conn.execute(
                    "SELECT product_id, name, quantity, unit, exp_date FROM food_products WHERE exp_date <= ?;",
                    (today_str,)
                ).fetchall()
                conn.close()

                with self._lock:
                    for row in rows:
                        p_id = row["product_id"]
                        p_name = row["name"]
                        if p_id not in self._status:
                            self._status[p_id] = p_name
                            self._alerts.put(f"[ALERT] Produkt '{p_name}' (ID: {p_id}) jest przeterminowany!")

            except Exception:
                pass

            if self._stop_event.wait(timeout=self._interval):
                break

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._thread.join(timeout=1.0)

    def drain_alerts(self) -> List[str]:
        items: List[str] = []
        while True:
            try:
                items.append(self._alerts.get_nowait())
            except queue.Empty:
                break
        return items

    def get_status(self) -> int:
        with self._lock:
            return len(self._status)