import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, call
from zoneinfo import ZoneInfoNotFoundError

import pytest
from mysql.connector import InterfaceError, OperationalError

from app import create_app
from app.repositories import dashboard_repository, db
from app.repositories.dashboard_repository import DashboardRepository
from app.services import dashboard_service
from app.services.dashboard_service import DashboardService


TODAY = date(2026, 11, 28)
UNAVAILABLE = "\u66ab\u6642\u7121\u6cd5\u53d6\u5f97\u8cc7\u6599"
LABELS = (
    "\u4eca\u65e5\u8a02\u4f4d",
    "\u4eca\u65e5\u5916\u5e36\u8a02\u55ae",
    "\u83dc\u55ae\u54c1\u9805",
)
EXPECTED_QUERIES = [
    (
        "SELECT COUNT(*) AS total FROM reservations "
        "WHERE reservation_date = %s AND status IN (%s, %s, %s)",
        (TODAY, "pending", "confirmed", "completed"),
    ),
    (
        "SELECT COUNT(*) AS total FROM orders "
        "WHERE pickup_date = %s AND order_type = %s AND status <> %s",
        (TODAY, "takeout", "cancelled"),
    ),
    ("SELECT COUNT(*) AS total FROM menu_items", ()),
]


class DashboardConfig:
    TESTING = True
    SECRET_KEY = "dashboard-test-only"
    RESTAURANT_NAME = "Test Restaurant"


@pytest.fixture
def app():
    return create_app(DashboardConfig)


@pytest.fixture
def signed_in_client(app):
    client = app.test_client()
    with client.session_transaction() as session:
        session["admin_logged_in"] = True
    return client


def card_values(response):
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    matches = re.findall(r"<article>\s*<span>([^<]+)</span>\s*<strong>([^<]+)</strong>", html)
    assert tuple(label for label, _ in matches) == LABELS
    return [value for _, value in matches]


class CountingCursor:
    def __init__(self, connection):
        self.cursor = connection.cursor()
        self.events = []
        self.awaiting_result = False

    def execute(self, sql, params):
        assert not self.awaiting_result
        assert sql.lstrip().startswith("SELECT COUNT(*)")
        self.events.append(("execute", " ".join(sql.split()), params))
        self.awaiting_result = True
        adapted = tuple(value.isoformat() if isinstance(value, date) else value for value in params)
        self.cursor.execute(sql.replace("%s", "?"), adapted)

    def fetchone(self):
        assert self.awaiting_result
        self.events.append(("fetchone",))
        self.awaiting_result = False
        row = self.cursor.fetchone()
        return {"total": row[0]} if row else None


@pytest.fixture
def memory_db():
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE reservations (reservation_date TEXT, status TEXT, party_size INT, created_at TEXT);
        CREATE TABLE orders (pickup_date TEXT, order_type TEXT, status TEXT, created_at TEXT);
        CREATE TABLE menu_items (is_available INT);
    """)
    yield connection
    connection.close()


@pytest.mark.parametrize("with_data", [False, True])
def test_counts_filter_rows_and_consume_each_result(app, memory_db, monkeypatch, with_data):
    if with_data:
        memory_db.executemany("INSERT INTO reservations VALUES (?, ?, ?, ?)", [
            ("2026-11-28", "pending", 4, "2026-11-26"),
            ("2026-11-28", "confirmed", 3, "2026-11-27"),
            ("2026-11-28", "completed", 6, "2026-11-27"),
            ("2026-11-28", "cancelled", 2, "2026-11-28"),
            ("2026-11-28", "no_show", 3, "2026-11-28"),
            ("2026-11-27", "confirmed", 2, "2026-11-28"),
        ])
        memory_db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", [
            ("2026-11-28", "takeout", state, "2026-11-27")
            for state in ("pending", "accepted", "preparing", "ready", "completed")
        ] + [
            ("2026-11-28", "dine_in", "completed", "2026-11-28"),
            ("2026-11-28", "takeout", "cancelled", "2026-11-28"),
            ("2026-11-29", "takeout", "completed", "2026-11-28"),
        ])
        memory_db.executemany("INSERT INTO menu_items VALUES (?)", [(1,), (0,)])
    cursor = CountingCursor(memory_db)
    cursor_opens = []

    @contextmanager
    def get_cursor():
        cursor_opens.append(True)
        try:
            yield cursor
        finally:
            cursor.cursor.close()

    monkeypatch.setattr(dashboard_repository, "get_cursor", get_cursor)
    with app.app_context():
        assert DashboardRepository.get_counts(TODAY) == {
            "reservations": 3 if with_data else 0,
            "takeout_orders": 5 if with_data else 0,
            "menu_items": 2 if with_data else 0,
        }
    assert cursor_opens == [True]
    assert cursor.events == [
        event for sql, params in EXPECTED_QUERIES
        for event in (("execute", sql, params), ("fetchone",))
    ]


@pytest.mark.parametrize("failure_at", ["execute", "fetchone"])
def test_failed_cursor_is_closed_before_retrying_other_cards(
    signed_in_client, monkeypatch, caplog, failure_at,
):
    sensitive = "mysql://example:dashboard-test-secret@internal.example/db"
    first, fresh = Mock(), Mock()
    if failure_at == "execute":
        first.execute.side_effect = [None, OperationalError(sensitive)]
        first.fetchone.return_value = {"total": 0}
    else:
        first.fetchone.side_effect = [{"total": 0}, OperationalError(sensitive)]
    fresh.fetchone.return_value = {"total": 7}
    first_connection, fresh_connection = Mock(), Mock()
    first_connection.cursor.return_value = first
    fresh_connection.cursor.return_value = fresh
    sequence = Mock()
    sequence.attach_mock(first_connection, "first_connection")
    sequence.attach_mock(fresh_connection, "fresh_connection")
    sequence.attach_mock(first, "first_cursor")
    sequence.attach_mock(fresh, "fresh_cursor")
    connect = Mock(side_effect=[first_connection, fresh_connection])
    sequence.attach_mock(connect, "connect")
    monkeypatch.setattr(db, "get_connection", connect)
    response = signed_in_client.get("/admin/dashboard")

    assert card_values(response) == ["0", UNAVAILABLE, "7"]
    lifecycle = [
        event for event in sequence.mock_calls if not event[0].endswith(("execute", "fetchone"))
    ]
    assert lifecycle == [
        call.connect(), call.first_connection.cursor(dictionary=True),
        call.first_connection.rollback(), call.first_cursor.close(), call.first_connection.close(),
        call.connect(), call.fresh_connection.cursor(dictionary=True),
        call.fresh_cursor.close(), call.fresh_connection.close(),
    ]
    assert first.execute.call_count == 2
    assert first.fetchone.call_count == (1 if failure_at == "execute" else 2)
    fresh.fetchone.assert_called_once_with()
    assert "FROM menu_items" in fresh.execute.call_args.args[0]
    assert sensitive not in response.get_data(as_text=True)
    assert sensitive not in caplog.text
    assert caplog.messages == ["dashboard_stat_unavailable metric=takeout_orders"]
    assert all(record.exc_info is None for record in caplog.records)


def test_initial_connection_failure_marks_all_cards_unavailable(signed_in_client, monkeypatch, caplog):
    connect = Mock(side_effect=InterfaceError("secret-connection-value"))
    monkeypatch.setattr(dashboard_repository, "get_cursor", connect)
    response = signed_in_client.get("/admin/dashboard")

    assert card_values(response) == [UNAVAILABLE] * 3
    connect.assert_called_once_with()
    assert caplog.messages == ["dashboard_connection_unavailable"]
    assert caplog.records[0].exc_info is None
    assert "secret-connection-value" not in response.get_data(as_text=True)


def test_failed_reconnect_preserves_earlier_count(app, monkeypatch):
    cursor = Mock()
    cursor.fetchone.side_effect = [{"total": 4}, OperationalError("query failed")]

    @contextmanager
    def first_cursor():
        yield cursor

    connect = Mock(side_effect=[first_cursor(), InterfaceError("reconnect failed")])
    monkeypatch.setattr(dashboard_repository, "get_cursor", connect)
    with app.app_context():
        assert DashboardRepository.get_counts(TODAY) == {
            "reservations": 4, "takeout_orders": None, "menu_items": None,
        }
    assert connect.call_count == 2
    assert cursor.execute.call_count == 2


@pytest.mark.parametrize(("hour", "minute", "expected_day"), [(15, 59, 28), (16, 0, 29)])
def test_taipei_date_is_calculated_once_for_both_queries(
    app, monkeypatch, hour, minute, expected_day,
):
    instant = datetime(2026, 11, 28, hour, minute, tzinfo=timezone.utc)
    clock = Mock(side_effect=lambda tz: instant.astimezone(tz))
    monkeypatch.setattr(dashboard_service, "datetime", SimpleNamespace(now=clock))
    cursor = Mock()
    cursor.fetchone.return_value = {"total": 0}

    @contextmanager
    def get_cursor():
        yield cursor

    monkeypatch.setattr(dashboard_repository, "get_cursor", get_cursor)
    with app.app_context():
        DashboardService.get_counts()

    clock.assert_called_once()
    first, second, _ = cursor.execute.call_args_list
    expected = date(2026, 11, expected_day)
    assert first.args[1][0] == second.args[1][0] == expected


def test_missing_taipei_data_only_queries_menu(signed_in_client, monkeypatch, caplog):
    timezone_lookup = Mock(side_effect=ZoneInfoNotFoundError("sensitive-path"))
    monkeypatch.setattr(dashboard_service, "ZoneInfo", timezone_lookup)
    cursor = Mock()
    cursor.fetchone.return_value = {"total": 12}

    @contextmanager
    def get_cursor():
        yield cursor

    monkeypatch.setattr(dashboard_repository, "get_cursor", get_cursor)
    response = signed_in_client.get("/admin/dashboard")

    assert card_values(response) == [UNAVAILABLE, UNAVAILABLE, "12"]
    timezone_lookup.assert_called_once_with("Asia/Taipei")
    cursor.execute.assert_called_once_with(*EXPECTED_QUERIES[2])
    cursor.fetchone.assert_called_once_with()
    assert caplog.messages == ["dashboard_timezone_unavailable"]
    assert "sensitive-path" not in response.get_data(as_text=True)


@pytest.mark.parametrize("path", ["/admin", "/admin/dashboard"])
def test_anonymous_dashboard_does_not_query(app, monkeypatch, path):
    connect = Mock()
    monkeypatch.setattr(dashboard_repository, "get_cursor", connect)
    response = app.test_client().get(path)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/login")
    connect.assert_not_called()


@pytest.mark.parametrize("path", ["/admin", "/admin/dashboard"])
def test_reload_uses_fresh_counts_on_both_urls(signed_in_client, monkeypatch, path):
    cursor = Mock()
    cursor.fetchone.side_effect = [
        {"total": value} for value in (0, 0, 2, 3, 5, 4)
    ]

    @contextmanager
    def get_cursor():
        yield cursor

    connect = Mock(side_effect=get_cursor)
    monkeypatch.setattr(dashboard_repository, "get_cursor", connect)
    assert card_values(signed_in_client.get(path)) == ["0", "0", "2"]
    assert card_values(signed_in_client.get(path)) == ["3", "5", "4"]
    assert connect.call_args_list == [call(), call()]
    assert cursor.fetchone.call_count == 6
