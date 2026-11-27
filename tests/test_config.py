import ast
from pathlib import Path
from unittest.mock import Mock, call

import pytest
from flask import session
from mysql.connector import errors as mysql_errors
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import _get_bool, _get_debug, _get_positive_int, _get_secret_key


def test_production_requires_secret_key(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError):
        _get_secret_key("production")


def test_production_rejects_weak_secret_key(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "change-this-secret-key")

    with pytest.raises(RuntimeError):
        _get_secret_key("production")


def test_development_uses_generated_secret_without_weak_fallback(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)

    secret_key = _get_secret_key("development")

    assert secret_key
    assert secret_key != "dev-secret-key"
    assert secret_key != "change-this-secret-key"


def test_session_cookie_defaults_for_development():
    class DevelopmentConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = True
        RESTAURANT_NAME = "測試餐廳"
        SESSION_COOKIE_HTTPONLY = True
        SESSION_COOKIE_SAMESITE = "Lax"
        SESSION_COOKIE_SECURE = False

    from app import create_app

    app = create_app(DevelopmentConfig)

    assert app.config["DEBUG"] is True
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["SESSION_COOKIE_SECURE"] is False


def test_session_cookie_defaults_for_production():
    class ProductionConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = False
        RESTAURANT_NAME = "測試餐廳"
        SESSION_COOKIE_HTTPONLY = True
        SESSION_COOKIE_SAMESITE = "Lax"
        SESSION_COOKIE_SECURE = True

    from app import create_app

    app = create_app(ProductionConfig)

    assert app.config["DEBUG"] is False
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["SESSION_COOKIE_SECURE"] is True


def test_development_session_cookie_works_over_http():
    class DevelopmentConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = True
        RESTAURANT_NAME = "測試餐廳"
        SESSION_COOKIE_HTTPONLY = True
        SESSION_COOKIE_SAMESITE = "Lax"
        SESSION_COOKIE_SECURE = False

    from app import create_app

    app = create_app(DevelopmentConfig)

    @app.get("/set-session-for-test")
    def set_session_for_test():
        session["admin_logged_in"] = True
        return "ok"

    response = app.test_client().get("/set-session-for-test")
    cookie = response.headers["Set-Cookie"]

    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Secure" not in cookie


def test_production_session_cookie_uses_secure_flag():
    class ProductionConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = False
        RESTAURANT_NAME = "測試餐廳"
        SESSION_COOKIE_HTTPONLY = True
        SESSION_COOKIE_SAMESITE = "Lax"
        SESSION_COOKIE_SECURE = True

    from app import create_app

    app = create_app(ProductionConfig)

    @app.get("/set-session-for-test")
    def set_session_for_test():
        session["admin_logged_in"] = True
        return "ok"

    response = app.test_client().get("/set-session-for-test")
    cookie = response.headers["Set-Cookie"]

    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Secure" in cookie


def test_env_bool_parser():
    assert _get_bool("MISSING_BOOL", default=True) is True
    assert _get_bool("MISSING_BOOL", default=False) is False


def test_positive_int_parser_uses_safe_default(monkeypatch):
    monkeypatch.setenv("MYSQL_CONNECT_TIMEOUT", "7")
    assert _get_positive_int("MYSQL_CONNECT_TIMEOUT", 10) == 7

    monkeypatch.setenv("MYSQL_CONNECT_TIMEOUT", "0")
    assert _get_positive_int("MYSQL_CONNECT_TIMEOUT", 10) == 10

    monkeypatch.setenv("MYSQL_CONNECT_TIMEOUT", "invalid")
    assert _get_positive_int("MYSQL_CONNECT_TIMEOUT", 10) == 10


def test_production_debug_is_disabled_even_when_env_requests_it(monkeypatch):
    monkeypatch.setenv("FLASK_DEBUG", "true")

    assert _get_debug("production") is False


def test_development_debug_still_uses_env_setting(monkeypatch):
    monkeypatch.setenv("FLASK_DEBUG", "true")

    assert _get_debug("development") is True


def test_production_proxy_fix_only_trusts_forwarded_protocol():
    class ProductionProxyConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = False
        RESTAURANT_NAME = "測試餐廳"
        TRUST_PROXY_HEADERS = True

    from app import create_app

    app = create_app(ProductionProxyConfig)

    assert isinstance(app.wsgi_app, ProxyFix)
    assert app.wsgi_app.x_for == 0
    assert app.wsgi_app.x_proto == 1
    assert app.wsgi_app.x_host == 0
    assert app.wsgi_app.x_port == 0
    assert app.wsgi_app.x_prefix == 0


@pytest.fixture
def health_client():
    from app import create_app

    class HealthConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = False
        RESTAURANT_NAME = "Test Restaurant"

    return create_app(HealthConfig).test_client()


@pytest.fixture
def readiness_db(monkeypatch):
    from app.repositories import db

    get_connection = Mock()
    cursor = get_connection.return_value.cursor.return_value
    cursor.fetchone.return_value = {"1": 1}
    monkeypatch.setattr(db, "get_connection", get_connection)
    return get_connection, cursor


def test_healthz_is_liveness_only(health_client, readiness_db):
    get_connection, _ = readiness_db

    response = health_client.get("/healthz")

    get_connection.assert_not_called()
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_readyz_checks_database_connection(health_client, readiness_db):
    get_connection, cursor = readiness_db

    response = health_client.get("/readyz")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ready"}
    get_connection.assert_called_once_with()
    get_connection.return_value.cursor.assert_called_once_with(dictionary=True)
    assert cursor.method_calls == [call.execute("SELECT 1"), call.fetchone(), call.close()]
    get_connection.return_value.close.assert_called_once_with()


@pytest.mark.parametrize(
    ("operation", "error_class", "errno", "expected_error"),
    [
        ("connect", mysql_errors.InterfaceError, 2003, "type=InterfaceError errno=2003"),
        ("execute", mysql_errors.ProgrammingError, 1064, "type=ProgrammingError errno=1064"),
        ("fetchone", RuntimeError, None, "type=Exception"),
        ("close", mysql_errors.InternalError, -1, "type=InternalError"),
        ("connect", mysql_errors.InterfaceError, "fake-secret-value", "type=InterfaceError"),
    ],
    ids=["connect", "execute", "fetch", "close", "non-integer-error-code"],
)
def test_readyz_database_errors_use_safe_logs(
    health_client, readiness_db, caplog, operation, error_class, errno, expected_error
):
    get_connection, cursor = readiness_db
    error = error_class("mysql://demo-user:fake-secret-value@example.invalid/database")
    error.errno = errno
    failed_call = get_connection if operation == "connect" else getattr(cursor, operation)
    failed_call.side_effect = error

    response = health_client.get("/readyz")

    assert response.status_code == 503
    assert response.get_json() == {"status": "unavailable"}
    failed_call.assert_called_once()
    assert caplog.messages == [f"Readiness check failed. {expected_error}"]
    assert caplog.records[0].exc_info is None
    assert caplog.records[0].stack_info is None


@pytest.mark.parametrize("row", [None, {"1": 0}, {"unexpected": "fake-secret-value"}])
def test_readyz_rejects_unexpected_rows(health_client, readiness_db, caplog, row):
    get_connection, cursor = readiness_db
    cursor.fetchone.return_value = row

    response = health_client.get("/readyz")

    assert response.status_code == 503
    assert response.get_json() == {"status": "unavailable"}
    cursor.close.assert_called_once_with()
    get_connection.return_value.close.assert_called_once_with()
    assert caplog.messages == ["Readiness check failed. type=UnexpectedResult"]


def test_run_module_keeps_development_server_behind_main_guard():
    run_path = Path(__file__).resolve().parents[1] / "run.py"
    module = ast.parse(run_path.read_text(encoding="utf-8"))

    main_guards = [
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    ]

    assert len(main_guards) == 1
    assert any(
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Call)
        and isinstance(statement.value.func, ast.Attribute)
        and statement.value.func.attr == "run"
        for statement in main_guards[0].body
    )
