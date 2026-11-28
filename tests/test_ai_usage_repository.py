import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
from threading import Barrier
from unittest.mock import Mock, call

import pytest

from app.repositories import ai_usage_repository
from app.repositories.ai_usage_repository import AiUsageRepository


@pytest.mark.parametrize("affected", [0, 1])
def test_reservation_uses_conditional_update_and_returns_after_context_exit(monkeypatch, affected):
    today = date(2026, 11, 28)
    cursor = Mock(rowcount=affected)
    events = []

    @contextmanager
    def get_cursor(commit=False):
        assert commit is True
        yield cursor
        events.append("commit")

    monkeypatch.setattr(ai_usage_repository, "get_cursor", get_cursor)
    assert AiUsageRepository.reserve(today, 50) is (affected == 1)
    assert events == ["commit"]
    assert cursor.execute.call_args_list == [
        call("SET SESSION innodb_lock_wait_timeout = %s", (3,)),
        call(
            "INSERT INTO ai_daily_usage (usage_date) VALUES (%s) "
            "ON DUPLICATE KEY UPDATE usage_date = usage_date",
            (today,),
        ),
        call(
            "UPDATE ai_daily_usage SET reserved_requests = reserved_requests + 1 "
            "WHERE usage_date = %s AND reserved_requests < %s",
            (today, 50),
        ),
    ]


def test_invalid_affected_row_count_requests_rollback(monkeypatch):
    cursor = Mock(rowcount=-1)
    rollback = Mock()

    @contextmanager
    def get_cursor(commit=False):
        try:
            yield cursor
        except Exception:
            rollback()
            raise

    monkeypatch.setattr(ai_usage_repository, "get_cursor", get_cursor)
    with pytest.raises(RuntimeError, match="Unexpected AI usage"):
        AiUsageRepository.reserve(date(2026, 11, 28), 50)
    rollback.assert_called_once_with()


class SQLiteCursor:
    """Translate the scoped upsert and bind dates for the isolated SQLite ledger."""

    def __init__(self, connection):
        self.cursor = connection.cursor()

    @property
    def rowcount(self):
        return self.cursor.rowcount

    def execute(self, sql, params):
        if sql.startswith("SET SESSION"):
            return
        sql = sql.replace("ON DUPLICATE KEY UPDATE usage_date = usage_date",
                          "ON CONFLICT(usage_date) DO NOTHING")
        params = tuple(value.isoformat() if isinstance(value, date) else value for value in params)
        self.cursor.execute(sql.replace("%s", "?"), params)


def test_parallel_connections_share_last_slot_and_days_are_independent(monkeypatch, tmp_path):
    database_file = tmp_path / "isolated-quota.sqlite3"
    day = date(2026, 11, 28)
    tomorrow = date(2026, 11, 29)
    with sqlite3.connect(database_file) as connection:
        connection.execute("CREATE TABLE ai_daily_usage ("
                           "usage_date TEXT PRIMARY KEY, reserved_requests INTEGER NOT NULL DEFAULT 0)")
        connection.execute("INSERT INTO ai_daily_usage VALUES (?, ?)", (day.isoformat(), 49))
    connection.close()

    @contextmanager
    def get_cursor(commit=False):
        assert commit is True
        connection = sqlite3.connect(database_file, timeout=5)
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield SQLiteCursor(connection)
            connection.commit()
        finally:
            connection.close()

    monkeypatch.setattr(ai_usage_repository, "get_cursor", get_cursor)
    barrier = Barrier(8)

    def request(_):
        barrier.wait(timeout=5)
        return AiUsageRepository.reserve(day, 50)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(request, range(8)))

    assert results.count(True) == 1
    assert results.count(False) == 7
    # New connections see the committed counter even after earlier connections close.
    assert AiUsageRepository.reserve(day, 50) is False
    assert AiUsageRepository.reserve(tomorrow, 50) is True
    assert AiUsageRepository.reserve(tomorrow, 50) is True
    with sqlite3.connect(database_file) as connection:
        rows = connection.execute("SELECT * FROM ai_daily_usage ORDER BY usage_date").fetchall()
    connection.close()
    assert rows == [(day.isoformat(), 50), (tomorrow.isoformat(), 2)]
