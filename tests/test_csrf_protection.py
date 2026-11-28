import base64
import hashlib
import hmac
import re
from pathlib import Path

import pytest

from app import create_app
from app.config import Config
from app.services.ai_recommendation_service import AiRecommendationService
from app.services.auth_service import AuthService
from app.services.dashboard_service import DashboardService
from app.services.line_service import LineService
from app.services.order_service import OrderService
from app.services.reservation_service import ReservationService


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class CsrfTestConfig:
    TESTING = True
    DEBUG = False
    SECRET_KEY = "csrf-integration-test-secret"
    RESTAURANT_NAME = "測試餐廳"
    IS_PRODUCTION = False
    WTF_CSRF_ENABLED = True
    LINE_CHANNEL_SECRET = "csrf-test-channel-secret"


@pytest.fixture(autouse=True)
def stub_dashboard_counts(monkeypatch):
    monkeypatch.setattr(DashboardService, "get_counts", lambda: {
        "reservations": 0, "takeout_orders": 0, "menu_items": 0,
    })


def _form_token(response):
    match = re.search(br'name="csrf_token" value="([^"]+)"', response.data)
    assert match, "Response did not contain a CSRF form token."
    return match.group(1).decode("utf-8")


def _public_token(client):
    return _form_token(client.get("/reservations"))


def _admin_token(client):
    return _form_token(client.get("/admin/dashboard"))


def _admin_session(client):
    with client.session_transaction() as session:
        session["admin_logged_in"] = True
        session["admin_username"] = "csrf-admin"


def test_csrf_is_enabled_by_default_for_the_integration_app():
    app = create_app(CsrfTestConfig)

    assert Config.WTF_CSRF_ENABLED is True
    assert Config.WTF_CSRF_SSL_STRICT is Config.IS_PRODUCTION
    assert app.config["WTF_CSRF_ENABLED"] is True
    assert "X-CSRFToken" in app.config["WTF_CSRF_HEADERS"]


def test_reservation_rejects_missing_token_and_accepts_hidden_form_token(monkeypatch):
    app = create_app(CsrfTestConfig)
    client = app.test_client()
    captured = {}
    monkeypatch.setattr(
        ReservationService,
        "create_reservation",
        staticmethod(lambda data: captured.update(data=dict(data)) or {"id": 1}),
    )
    payload = {
        "customer_name": "測試顧客",
        "customer_phone": "0912345678",
        "reservation_date": "2026-12-01",
        "reservation_time": "18:30",
        "party_size": "2",
    }

    rejected = client.post("/reservations", data=payload)
    assert rejected.status_code == 400
    assert rejected.get_json()["ok"] is False

    accepted = client.post("/reservations", data={**payload, "csrf_token": _public_token(client)})
    assert accepted.status_code == 201
    assert captured["data"]["customer_name"] == "測試顧客"


def test_json_order_endpoints_require_csrf_header(monkeypatch):
    app = create_app(CsrfTestConfig)
    client = app.test_client()
    captured = []
    monkeypatch.setattr(
        OrderService,
        "create_order",
        staticmethod(lambda data: captured.append(("takeout", data)) or {"id": 1}),
    )
    monkeypatch.setattr(
        OrderService,
        "create_dine_in_order",
        staticmethod(lambda data: captured.append(("dine_in", data)) or {"id": 2}),
    )
    token = _public_token(client)

    rejected = client.post("/orders", json={"items": []})
    assert rejected.status_code == 400
    assert rejected.get_json()["message"]

    takeout = client.post(
        "/orders",
        json={"items": []},
        headers={"X-CSRFToken": token},
    )
    dine_in = client.post(
        "/orders/dine-in",
        json={"items": []},
        headers={"X-CSRFToken": token},
    )
    assert takeout.status_code == 201
    assert dine_in.status_code == 201
    assert [kind for kind, _ in captured] == ["takeout", "dine_in"]


def test_ai_recommendation_requires_csrf_before_calling_service(monkeypatch):
    app = create_app(CsrfTestConfig)
    client = app.test_client()
    calls = []
    monkeypatch.setattr(
        AiRecommendationService,
        "build_recommendation",
        staticmethod(
            lambda data, client_ip, session_id: calls.append(data)
            or {"ok": True, "items": [], "fixed_total": 0}
        ),
    )
    payload = {"mode": "menu", "party_size": 2, "budget": 1000}

    rejected = client.post("/api/ai/recommendations", json=payload)
    assert rejected.status_code == 400
    assert not calls

    accepted = client.post(
        "/api/ai/recommendations",
        json=payload,
        headers={"X-CSRFToken": _public_token(client)},
    )
    assert accepted.status_code == 200
    assert calls == [payload]


def test_login_and_logout_require_csrf_and_logout_is_post_only(monkeypatch):
    app = create_app(CsrfTestConfig)
    client = app.test_client()
    user = {
        "id": 1,
        "username": "csrf-admin",
        "display_name": "CSRF 管理員",
        "role": "owner",
    }
    monkeypatch.setattr(AuthService, "authenticate", staticmethod(lambda username, password: user))

    rejected = client.post("/admin/login", data={"username": "csrf-admin", "password": "password"})
    assert rejected.status_code == 400
    assert "表單驗證失效" in rejected.get_data(as_text=True)

    login_page = client.get("/admin/login")
    login = client.post(
        "/admin/login",
        data={"username": "csrf-admin", "password": "password", "csrf_token": _form_token(login_page)},
    )
    assert login.status_code == 302
    assert client.get("/admin/logout").status_code == 405

    logout = client.post("/admin/logout", data={"csrf_token": _admin_token(client)})
    assert logout.status_code == 302
    with client.session_transaction() as session:
        assert not session.get("admin_logged_in")


def test_admin_post_and_test_line_require_login_and_csrf(monkeypatch):
    app = create_app(CsrfTestConfig)
    client = app.test_client()

    _admin_session(client)
    no_token = client.post("/test-line")
    assert no_token.status_code == 400

    monkeypatch.setattr(LineService, "is_user_notification_configured", classmethod(lambda cls: True))
    monkeypatch.setattr(LineService, "send_test_message", classmethod(lambda cls: {"ok": True}))
    accepted = client.post("/test-line", data={"csrf_token": _admin_token(client)})
    assert accepted.status_code == 200
    assert "LINE 通知測試已送出" in accepted.get_data(as_text=True)

    anonymous = app.test_client()
    login_page = anonymous.get("/admin/login")
    blocked = anonymous.post("/test-line", data={"csrf_token": _form_token(login_page)})
    assert blocked.status_code == 302
    assert "/admin/login" in blocked.headers["Location"]


def test_admin_crud_post_requires_csrf_before_service_is_called(monkeypatch):
    app = create_app(CsrfTestConfig)
    client = app.test_client()
    _admin_session(client)
    calls = []
    monkeypatch.setattr(
        ReservationService,
        "delete_reservation",
        staticmethod(lambda reservation_id: calls.append(reservation_id)),
    )

    rejected = client.post("/admin/reservations/7/delete")
    assert rejected.status_code == 400
    assert not calls

    accepted = client.post(
        "/admin/reservations/7/delete",
        data={"csrf_token": _admin_token(client)},
    )
    assert accepted.status_code == 302
    assert calls == [7]


def test_test_line_remains_disabled_in_production(monkeypatch):
    class ProductionCsrfConfig(CsrfTestConfig):
        IS_PRODUCTION = True

    app = create_app(ProductionCsrfConfig)
    client = app.test_client()
    _admin_session(client)
    monkeypatch.setattr(LineService, "is_user_notification_configured", classmethod(lambda cls: True))

    response = client.post("/test-line", data={"csrf_token": _admin_token(client)})
    assert response.status_code == 404


def test_line_webhook_is_csrf_exempt_but_requires_valid_signature():
    app = create_app(CsrfTestConfig)
    client = app.test_client()
    body = b'{"events":[]}'
    signature = base64.b64encode(
        hmac.new(
            CsrfTestConfig.LINE_CHANNEL_SECRET.encode("utf-8"),
            body,
            hashlib.sha256,
        ).digest()
    ).decode("utf-8")

    response = client.post(
        "/line/webhook",
        data=body,
        content_type="application/json",
        headers={"X-Line-Signature": signature},
    )
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}

    rejected = client.post("/line/webhook", data=body, content_type="application/json")
    assert rejected.status_code == 400


def test_every_native_post_template_includes_a_csrf_field():
    template_paths = [
        "app/templates/reservation.html",
        "app/templates/admin/base_admin.html",
        "app/templates/admin/login.html",
        "app/templates/admin/dashboard.html",
        "app/templates/admin/completed_orders.html",
        "app/templates/admin/daily_prices.html",
        "app/templates/admin/daily_price_form.html",
        "app/templates/admin/kitchen.html",
        "app/templates/admin/menu_form.html",
        "app/templates/admin/menu_items.html",
        "app/templates/admin/orders.html",
        "app/templates/admin/order_form.html",
        "app/templates/admin/reservations.html",
        "app/templates/admin/reservation_form.html",
    ]

    for relative_path in template_paths:
        source = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")
        assert '{% include "components/csrf_field.html" %}' in source

    base_template = (PROJECT_ROOT / "app/templates/base.html").read_text(encoding="utf-8")
    assert base_template.index("js/csrf.js") < base_template.index("{% block scripts %}")
