import ast
from pathlib import Path

import pytest
from flask import session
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


def test_healthz_is_liveness_only():
    class HealthConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = False
        RESTAURANT_NAME = "測試餐廳"

    from app import create_app

    response = create_app(HealthConfig).test_client().get("/healthz")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_readyz_returns_generic_503_when_database_is_unavailable(monkeypatch):
    class HealthConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = False
        RESTAURANT_NAME = "測試餐廳"

    from app.routes import public_routes
    from app import create_app

    def unavailable_cursor():
        raise RuntimeError("database unavailable")
        yield

    monkeypatch.setattr(public_routes, "get_cursor", unavailable_cursor)

    response = create_app(HealthConfig).test_client().get("/readyz")

    assert response.status_code == 503
    assert response.get_json() == {"status": "unavailable"}


def test_readyz_checks_database_connection(monkeypatch):
    class HealthConfig:
        TESTING = True
        SECRET_KEY = "test"
        DEBUG = False
        RESTAURANT_NAME = "測試餐廳"

    from contextlib import contextmanager

    from app.routes import public_routes
    from app import create_app

    executed_sql = []

    class Cursor:
        def execute(self, sql):
            executed_sql.append(sql)

    @contextmanager
    def available_cursor():
        yield Cursor()

    monkeypatch.setattr(public_routes, "get_cursor", available_cursor)

    response = create_app(HealthConfig).test_client().get("/readyz")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ready"}
    assert executed_sql == ["SELECT 1"]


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
