from datetime import datetime
from pathlib import Path
import time
import pytest

from database import PantryRepository
from worker import ExpiryMonitorWorker


class _FakeDateTime:
    current = datetime(2026, 5, 10, 10, 0, 0)

    @classmethod
    def now(cls) -> datetime:
        return cls.current


def test_expiry_worker_detects_expired_and_stops_cleanly(
    monkeypatch: pytest.MonkeyPatch, db_path: Path, repo: PantryRepository
) -> None:
    repo.save_shelf_with_products(
        "Lodówka",
        "Kuchnia",
        [
            {"name": "Stare Mleko", "quantity": 1.0, "unit": "l", "exp_date": "2026-05-10"},
            {"name": "Świeży Sok", "quantity": 2.0, "unit": "l", "exp_date": "2026-05-15"},
        ],
    )

    _FakeDateTime.current = datetime(2026, 5, 10, 10, 0, 0)
    monkeypatch.setattr("worker.datetime", _FakeDateTime)

    monitor = ExpiryMonitorWorker(db_path=str(db_path), check_interval=0.02)
    monitor.start()
    try:
        assert monitor._thread.is_alive()
        time.sleep(0.1)
        alerts = monitor.drain_alerts()
        threat_count = monitor.get_status()
    finally:
        monitor.stop()

    assert len(alerts) == 1
    assert "Stare Mleko" in alerts[0]
    assert threat_count == 1
    assert not monitor._thread.is_alive()


def test_expiry_worker_just_before_deadline_with_monkeypatch(
    monkeypatch: pytest.MonkeyPatch, db_path: Path, repo: PantryRepository
) -> None:
    repo.save_shelf_with_products(
        "Lodówka",
        "Kuchnia",
        [
            {"name": "Jogurt tuż przed terminem", "quantity": 1.0, "unit": "szt", "exp_date": "2026-05-11"},
        ],
    )

    _FakeDateTime.current = datetime(2026, 5, 10, 9, 0, 0)
    monkeypatch.setattr("worker.datetime", _FakeDateTime)

    first_monitor = ExpiryMonitorWorker(db_path=str(db_path), check_interval=0.02)
    first_monitor.start()
    try:
        time.sleep(0.08)
        early_alerts = first_monitor.drain_alerts()
    finally:
        first_monitor.stop()

    _FakeDateTime.current = datetime(2026, 5, 11, 9, 0, 0)
    second_monitor = ExpiryMonitorWorker(db_path=str(db_path), check_interval=0.02)
    second_monitor.start()
    try:
        time.sleep(0.08)
        due_alerts = second_monitor.drain_alerts()
    finally:
        second_monitor.stop()

    assert early_alerts == []
    assert len(due_alerts) == 1
    assert "Jogurt tuż przed terminem" in due_alerts[0]