import json
import logging
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from mysql.connector import DatabaseError

from app import create_app
from app.extensions import csrf
from app.repositories import db
from app.repositories.ai_usage_repository import AiUsageRepository
from app.services import ai_recommendation_service
from app.services.ai_recommendation_service import AiRecommendationService
from app.services.menu_service import MenuService


class BaseAIConfig:
    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test"
    RESTAURANT_NAME = "測試餐廳"
    AI_MOCK_MODE = True
    OPENAI_API_KEY = ""
    OPENAI_MODEL = ""
    OPENAI_API_BASE_URL = ""


class OpenAIConfig(BaseAIConfig):
    AI_MOCK_MODE = False
    OPENAI_API_KEY = "test-key"
    OPENAI_MODEL = "test-model"


class FakeResponses:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(output_text=json.dumps(self.payload, ensure_ascii=False))


class FakeOpenAIClient:
    def __init__(self, payload=None, error=None):
        self.responses = FakeResponses(payload=payload, error=error)


_reserve_with_mysql_cursor = AiUsageRepository.reserve


@pytest.fixture(autouse=True)
def reserve_usage(monkeypatch):
    reserve = Mock(return_value=True)
    monkeypatch.setattr(AiUsageRepository, "reserve", reserve)
    return reserve


def setup_function():
    AiRecommendationService._ip_calls.clear()
    AiRecommendationService._session_calls.clear()


def test_mock_mode_never_calls_openai(monkeypatch, reserve_usage):
    app = create_app(BaseAIConfig)
    app.config["OPENAI_API_KEY"] = "present-but-unused"
    app.config["OPENAI_MODEL"] = "present-but-unused"
    client = app.test_client()

    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: (_ for _ in ()).throw(AssertionError("OpenAI should not be called"))),
    )

    response = client.post("/api/ai/recommendations", json=_request_payload())

    data = response.get_json()
    assert response.status_code == 200
    assert data["ok"] is True
    assert data["items"]
    reserve_usage.assert_not_called()


def test_openai_mode_without_api_key_returns_503(monkeypatch):
    app = create_app(OpenAIConfig)
    app.config["OPENAI_API_KEY"] = ""
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))

    response = client.post("/api/ai/recommendations", json=_request_payload())

    assert response.status_code == 503
    assert response.get_json()["message"] == "AI 推薦目前尚未啟用"


def test_openai_mode_without_model_returns_503(monkeypatch):
    app = create_app(OpenAIConfig)
    app.config["OPENAI_MODEL"] = ""
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))

    response = client.post("/api/ai/recommendations", json=_request_payload())

    assert response.status_code == 503
    assert response.get_json()["message"] == "AI 推薦目前尚未啟用"


def test_openai_structured_response_is_validated_with_server_menu(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {
                    "menu_item_id": 2,
                    "quantity": 2,
                    "specification": "中",
                    "unit_price": 1,
                    "reason": "符合海鮮需求",
                },
                {
                    "menu_item_id": 3,
                    "quantity": 1,
                    "specification": "",
                    "unit_price": 9999,
                    "reason": "搭配一道時價料理",
                },
            ],
            "reason": "適合多人分享。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post("/api/ai/recommendations", json=_request_payload())

    data = response.get_json()
    assert response.status_code == 200
    assert data["ok"] is True
    assert fake_client.responses.calls
    assert fake_client.responses.calls[0]["model"] == "test-model"
    assert fake_client.responses.calls[0]["text"]["format"]["type"] == "json_schema"
    assert data["items"][0]["name"] == "塔香蛤蜊"
    assert data["items"][0]["unit_price"] == 420
    assert data["items"][0]["display_price_label"] == "中 NT$ 420"
    assert data["items"][1]["name"] == "烤鮮魚"
    assert data["items"][1]["unit_price"] == 0
    assert data["items"][1]["is_market_price"] is True
    assert 1750 <= data["fixed_total"] <= 2500
    assert data["market_price_count"] == 1
    assert "3900" not in data["reason"]
    assert "元" not in data["reason"]


def test_openai_invalid_items_are_excluded(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {"menu_item_id": 999, "quantity": 1, "specification": "", "reason": "不存在"},
                {"menu_item_id": 2, "quantity": 1, "specification": "特大", "reason": "錯誤規格"},
                {"menu_item_id": 1, "quantity": 1, "specification": "中", "reason": "不應有規格"},
                {"menu_item_id": 1, "quantity": 1, "specification": "", "reason": "有效餐點"},
            ],
            "reason": "測試排除錯誤品項。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post("/api/ai/recommendations", json=_request_payload())

    data = response.get_json()
    assert response.status_code == 200
    assert [item["menu_item_id"] for item in data["items"]] == [1]
    assert data["items"][0]["unit_price"] == 480


def test_openai_malformed_output_returns_friendly_503(monkeypatch):
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(output_text="not-json"))
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post("/api/ai/recommendations", json=_request_payload())

    assert response.status_code == 503
    assert response.get_json()["message"] == "AI 推薦目前暫時無法使用"


def test_openai_timeout_authentication_and_rate_limit_are_friendly(monkeypatch):
    class AuthenticationError(Exception):
        pass

    class RateLimitError(Exception):
        pass

    cases = [
        (TimeoutError("timeout"), "AI 服務忙碌中，請稍後再試"),
        (AuthenticationError("bad key"), "AI 推薦目前尚未啟用"),
        (RateLimitError("quota exceeded"), "AI 服務忙碌中，請稍後再試"),
    ]

    for error, expected_message in cases:
        setup_function()
        fake_client = FakeOpenAIClient(error=error)
        app = create_app(OpenAIConfig)
        client = app.test_client()
        monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))
        monkeypatch.setattr(
            AiRecommendationService,
            "_create_openai_client",
            classmethod(lambda cls: fake_client),
        )

        response = client.post("/api/ai/recommendations", json=_request_payload())

        assert response.status_code == 503
        assert response.get_json()["message"] == expected_message


def test_ai_input_validation_and_rate_limit(monkeypatch):
    app = create_app(BaseAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))

    assert client.post("/api/ai/recommendations", json={**_request_payload(), "party_size": 0}).status_code == 400
    setup_function()
    assert client.post("/api/ai/recommendations", json={**_request_payload(), "budget": -1}).status_code == 400
    setup_function()
    assert client.post("/api/ai/recommendations", json={**_request_payload(), "message": "x" * 501}).status_code == 400

    setup_function()
    for _ in range(5):
        assert client.post("/api/ai/recommendations", json=_request_payload()).status_code == 200
    assert client.post("/api/ai/recommendations", json=_request_payload()).status_code == 429


def test_budget_is_server_side_hard_cap_for_common_budget_levels(monkeypatch):
    budgets = [1000, 1500, 2500, 4000]

    for budget in budgets:
        setup_function()
        fake_client = FakeOpenAIClient(
            payload={
                "items": [
                    {"menu_item_id": 4, "quantity": 2, "specification": "", "reason": "故意超過預算"},
                    {"menu_item_id": 5, "quantity": 2, "specification": "", "reason": "故意超過預算"},
                    {"menu_item_id": 2, "quantity": 3, "specification": "中", "reason": "測試規格與數量"},
                    {"menu_item_id": 3, "quantity": 1, "specification": "", "reason": "時價不計固定價格"},
                ],
                "reason": "測試預算硬上限。",
            }
        )
        app = create_app(OpenAIConfig)
        client = app.test_client()
        monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_rich_menu_items))
        monkeypatch.setattr(
            AiRecommendationService,
            "_create_openai_client",
            classmethod(lambda cls: fake_client),
        )

        response = client.post(
            "/api/ai/recommendations",
            json={**_request_payload(), "budget": budget, "party_size": 6},
        )

        data = response.get_json()
        assert response.status_code == 200
        assert data["fixed_total"] <= budget
        assert any(item["is_market_price"] for item in data["items"])


def test_budget_utilization_improves_when_matching_items_are_available(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {"menu_item_id": 1, "quantity": 1, "specification": "", "reason": "先給低預算利用率"}
            ],
            "reason": "測試提高預算利用率。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_rich_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post(
        "/api/ai/recommendations",
        json={**_request_payload(), "budget": 4000, "party_size": 6},
    )

    data = response.get_json()
    assert response.status_code == 200
    assert 2800 <= data["fixed_total"] <= 4000
    assert len(data["items"]) <= 7


def test_quantity_and_specification_prices_are_recomputed_server_side(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {
                    "menu_item_id": 2,
                    "quantity": 3,
                    "specification": "中",
                    "unit_price": 1,
                    "reason": "偽造價格但有效規格",
                }
            ],
            "reason": "測試數量與規格價格。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post(
        "/api/ai/recommendations",
        json={**_request_payload(), "budget": 1500},
    )

    data = response.get_json()
    assert response.status_code == 200
    spec_item = next(item for item in data["items"] if item["menu_item_id"] == 2)
    assert spec_item["unit_price"] == 420
    assert spec_item["quantity"] == 3
    assert data["fixed_total"] <= 1500
    assert data["fixed_total"] >= 1260


def test_market_price_warning_notes_budget_can_change(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {"menu_item_id": 3, "quantity": 1, "specification": "", "reason": "時價料理"}
            ],
            "reason": "測試時價。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_fake_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post("/api/ai/recommendations", json={**_request_payload(), "budget": 1000})

    data = response.get_json()
    assert response.status_code == 200
    market_item = next(item for item in data["items"] if item["menu_item_id"] == 3)
    assert market_item["unit_price"] == 0
    assert market_item["is_market_price"] is True
    assert data["fixed_total"] <= 1000
    assert "時價料理未計入固定價格合計" in " ".join(data["warnings"])


def test_budget_utilization_does_not_force_unmatched_items(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {"menu_item_id": 1, "quantity": 1, "specification": "", "reason": "唯一符合限制的餐點"}
            ],
            "reason": "限制太多時不要硬塞。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_rich_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post(
        "/api/ai/recommendations",
        json={
            **_request_payload(),
            "budget": 4000,
            "preferences": ["只想吃白灼蝦"],
            "dietary_needs": ["不要其他菜"],
            "message": "只想吃白灼蝦，不要其他菜",
        },
    )

    data = response.get_json()
    assert response.status_code == 200
    assert data["fixed_total"] < 2800
    assert {item["menu_item_id"] for item in data["items"] if not item["is_market_price"]} == {1}


def test_budget_utilization_continues_when_ai_already_returned_max_items(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {"menu_item_id": 1, "quantity": 1, "specification": "", "reason": "海鮮"},
                {"menu_item_id": 2, "quantity": 1, "specification": "", "reason": "魚"},
                {"menu_item_id": 3, "quantity": 1, "specification": "", "reason": "蝦"},
                {"menu_item_id": 4, "quantity": 1, "specification": "", "reason": "海鮮"},
                {"menu_item_id": 5, "quantity": 1, "specification": "", "reason": "海鮮"},
                {"menu_item_id": 6, "quantity": 1, "specification": "", "reason": "海鮮"},
                {"menu_item_id": 7, "quantity": 1, "specification": "", "reason": "時價"},
            ],
            "reason": "固定價格合計約3900元。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_iterative_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post(
        "/api/ai/recommendations",
        json={
            **_request_payload(),
            "party_size": 6,
            "budget": 4000,
            "preferences": ["海鮮", "魚", "蝦"],
            "dietary_needs": ["不要辣"],
        },
    )

    data = response.get_json()
    assert response.status_code == 200
    assert 2800 <= data["fixed_total"] <= 4000
    assert len(data["items"]) == 7
    assert any(item["quantity"] > 1 for item in data["items"] if not item["is_market_price"])
    assert "3900" not in data["reason"]
    assert "2350" not in data["reason"]
    assert "元" not in data["reason"]


def test_budget_utilization_runs_after_invalid_ai_items_are_removed(monkeypatch):
    fake_client = FakeOpenAIClient(
        payload={
            "items": [
                {"menu_item_id": 999, "quantity": 1, "specification": "", "reason": "不存在"},
                {"menu_item_id": 1, "quantity": 1, "specification": "", "reason": "低利用率"},
            ],
            "reason": "固定價格合計約3900元。",
        }
    )
    app = create_app(OpenAIConfig)
    client = app.test_client()
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", staticmethod(_rich_menu_items))
    monkeypatch.setattr(
        AiRecommendationService,
        "_create_openai_client",
        classmethod(lambda cls: fake_client),
    )

    response = client.post(
        "/api/ai/recommendations",
        json={**_request_payload(), "party_size": 6, "budget": 4000},
    )

    data = response.get_json()
    assert response.status_code == 200
    assert 2800 <= data["fixed_total"] <= 4000
    assert 999 not in {item["menu_item_id"] for item in data["items"]}
    assert "3900" not in data["reason"]


def _request_payload():
    return {
        "mode": "takeout",
        "party_size": 4,
        "budget": 2500,
        "preferences": ["海鮮", "魚", "蝦"],
        "dietary_needs": ["不辣"],
        "message": "希望有魚、有蝦、有湯",
    }


def _fake_menu_items():
    return [
        {
            "menu_item_id": 1,
            "name": "白灼蝦",
            "category_name": "海鮮",
            "description": "",
            "price": 480,
            "display_price_label": "NT$ 480",
            "price_options": [],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 2,
            "name": "塔香蛤蜊",
            "category_name": "熱炒",
            "description": "",
            "price": 300,
            "display_price_label": "小 NT$ 300 / 中 NT$ 420",
            "price_options": [
                {"specification": "小", "price": 300, "label": "小 NT$300"},
                {"specification": "中", "price": 420, "label": "中 NT$420"},
            ],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 3,
            "name": "烤鮮魚",
            "category_name": "時價料理",
            "description": "",
            "price": 0,
            "display_price_label": "時價",
            "price_options": [],
            "is_market_price": True,
            "image_filename": "",
        },
    ]


def _rich_menu_items():
    items = _fake_menu_items()
    items.extend(
        [
            {
                "menu_item_id": 4,
                "name": "海鮮拼盤",
                "category_name": "海鮮",
                "description": "多人分享海鮮料理",
                "price": 1200,
                "display_price_label": "NT$ 1,200",
                "price_options": [],
                "is_market_price": False,
                "image_filename": "",
            },
            {
                "menu_item_id": 5,
                "name": "清蒸魚",
                "category_name": "海鮮",
                "description": "不辣魚料理",
                "price": 880,
                "display_price_label": "NT$ 880",
                "price_options": [],
                "is_market_price": False,
                "image_filename": "",
            },
            {
                "menu_item_id": 6,
                "name": "蒜蓉蝦",
                "category_name": "海鮮",
                "description": "蝦料理",
                "price": 680,
                "display_price_label": "NT$ 680",
                "price_options": [],
                "is_market_price": False,
                "image_filename": "",
            },
        ]
    )
    return items


def _iterative_menu_items():
    return [
        {
            "menu_item_id": 1,
            "name": "白灼蝦",
            "category_name": "海鮮",
            "description": "蝦料理",
            "price": 480,
            "display_price_label": "NT$ 480",
            "price_options": [],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 2,
            "name": "清蒸魚",
            "category_name": "海鮮",
            "description": "魚料理",
            "price": 420,
            "display_price_label": "NT$ 420",
            "price_options": [],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 3,
            "name": "蒜蓉蝦",
            "category_name": "海鮮",
            "description": "蝦料理",
            "price": 350,
            "display_price_label": "NT$ 350",
            "price_options": [],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 4,
            "name": "炒海瓜子",
            "category_name": "海鮮",
            "description": "海鮮熱炒",
            "price": 300,
            "display_price_label": "NT$ 300",
            "price_options": [],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 5,
            "name": "海鮮炒飯",
            "category_name": "主食",
            "description": "海鮮主食",
            "price": 400,
            "display_price_label": "NT$ 400",
            "price_options": [],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 6,
            "name": "蛤蜊湯",
            "category_name": "湯品",
            "description": "海鮮湯",
            "price": 400,
            "display_price_label": "NT$ 400",
            "price_options": [],
            "is_market_price": False,
            "image_filename": "",
        },
        {
            "menu_item_id": 7,
            "name": "現流鮮魚",
            "category_name": "時價料理",
            "description": "魚料理",
            "price": 0,
            "display_price_label": "時價",
            "price_options": [],
            "is_market_price": True,
            "image_filename": "",
        },
    ]


def _formal_test_client(monkeypatch, create, **config):
    app = create_app(OpenAIConfig)
    app.config.update(config)
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", _fake_menu_items)
    monkeypatch.setattr(AiRecommendationService, "_create_openai_client",
                        lambda: SimpleNamespace(responses=SimpleNamespace(create=create)))
    return app.test_client()


def _usage_events(caplog):
    return [json.loads(message) for message in caplog.messages
            if message.startswith('{"event": "ai_recommendation_usage"')]


@pytest.mark.parametrize("commit_fails", [False, True])
def test_paid_call_requires_completed_commit_and_cursor_exit(monkeypatch, caplog, commit_fails):
    caplog.set_level(logging.INFO)
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.rowcount = 1
    if commit_fails:
        connection.commit.side_effect = DatabaseError("secret-commit-value")
    monkeypatch.setattr(db, "get_connection", lambda: connection)
    monkeypatch.setattr(AiUsageRepository, "reserve", staticmethod(_reserve_with_mysql_cursor))

    def respond(**kwargs):
        assert connection.mock_calls[-3:] == [
            call.commit(), call.cursor().close(), call.close(),
        ]
        assert kwargs["max_output_tokens"] == 2000
        assert kwargs["truncation"] == "disabled"
        return SimpleNamespace(output_text='{"items":[],"reason":""}', status="completed",
                               usage=SimpleNamespace(input_tokens=12, output_tokens=3, total_tokens=15))

    create = Mock(side_effect=respond)
    client = _formal_test_client(monkeypatch, create)
    response = client.post("/api/ai/recommendations", json={
        **_request_payload(), "message": "private-user-note"
    })
    event, = _usage_events(caplog)
    assert "private-user-note" not in caplog.text
    assert "test-key" not in caplog.text
    assert event["model"] == "test-model"
    assert event["duration_ms"] >= 0
    if commit_fails:
        assert response.status_code == 503
        create.assert_not_called()
        connection.rollback.assert_called_once_with()
        connection.close.assert_called_once_with()
        assert event["status"] == "usage_store_error"
        assert event["total_tokens"] is None
        assert "secret-commit-value" not in caplog.text + response.get_data(as_text=True)
    else:
        assert response.status_code == 200
        create.assert_called_once()
        assert event["status"] == "success"
        assert (event["input_tokens"], event["output_tokens"], event["total_tokens"]) == (12, 3, 15)


@pytest.mark.parametrize("issue", ["connect", "missing_table", "timezone"])
def test_usage_failure_never_contacts_openai(monkeypatch, caplog, issue):
    monkeypatch.setattr(AiUsageRepository, "reserve", staticmethod(_reserve_with_mysql_cursor))
    create = Mock()
    client = _formal_test_client(monkeypatch, create)
    if issue == "timezone":
        monkeypatch.setattr(ai_recommendation_service, "ZoneInfo",
                            Mock(side_effect=ZoneInfoNotFoundError("private-zone-error")))
        connect = Mock()
    elif issue == "connect":
        connect = Mock(side_effect=DatabaseError("private-connect-error"))
    else:
        connect = Mock()
        connection = connect.return_value
        connection.cursor.return_value.execute.side_effect = [None, DatabaseError("private-missing-table")]
    monkeypatch.setattr(db, "get_connection", connect)

    response = client.post("/api/ai/recommendations", json=_request_payload())
    assert response.status_code == 503
    assert _usage_events(caplog)[0]["status"] == "usage_store_error"
    assert "private-" not in caplog.text + response.get_data(as_text=True)
    create.assert_not_called()
    if issue == "timezone":
        connect.assert_not_called()
    if issue == "missing_table":
        connection.commit.assert_not_called()
        connection.rollback.assert_called_once_with()


def test_daily_exhaustion_uses_taipei_date_and_retry_after(monkeypatch, caplog, reserve_usage):
    local_now = datetime(2026, 11, 28, 23, 59, 55, tzinfo=ZoneInfo("Asia/Taipei"))
    monkeypatch.setattr(ai_recommendation_service, "datetime", SimpleNamespace(
        now=lambda zone: local_now.astimezone(zone)
    ))
    reserve_usage.return_value = False
    create = Mock()
    client = _formal_test_client(monkeypatch, create, AI_DAILY_API_LIMIT=7)

    response = client.post("/api/ai/recommendations", json=_request_payload())
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "5"
    assert "\u4eca\u65e5" in response.get_json()["message"]
    reserve_usage.assert_called_once_with(local_now.date(), 7)
    create.assert_not_called()
    assert _usage_events(caplog)[0]["status"] == "quota_exhausted"


@pytest.mark.parametrize(("config", "status"), [
    ({"AI_DAILY_API_LIMIT": 0}, "paused"),
    ({"AI_DAILY_API_LIMIT": None}, "configuration_error"),
    ({"OPENAI_MAX_OUTPUT_TOKENS": 0}, "configuration_error"),
    ({"OPENAI_MAX_PAYLOAD_BYTES": 20}, "payload_rejected"),
])
def test_invalid_or_paused_request_does_not_reserve_or_call(monkeypatch, caplog, reserve_usage,
                                                           config, status):
    create = Mock()
    client = _formal_test_client(monkeypatch, create, **config)
    response = client.post("/api/ai/recommendations", json=_request_payload())
    assert response.status_code == 503
    reserve_usage.assert_not_called()
    create.assert_not_called()
    assert _usage_events(caplog)[0]["status"] == status


@pytest.mark.parametrize("incomplete", [True, False])
def test_upstream_failure_keeps_reservation(monkeypatch, caplog, reserve_usage, incomplete):
    create = Mock()
    if incomplete:
        create.return_value = SimpleNamespace(status="incomplete", output_text='{"items":[]}',
                                              usage=SimpleNamespace(output_tokens=17))
    else:
        create.side_effect = TimeoutError("sensitive-upstream-content")
    client = _formal_test_client(monkeypatch, create)
    response = client.post("/api/ai/recommendations", json=_request_payload())
    assert response.status_code == 503
    reserve_usage.assert_called_once()
    create.assert_called_once()
    event, = _usage_events(caplog)
    assert event["status"] == "upstream_error"
    assert event["output_tokens"] == (17 if incomplete else None)
    assert "sensitive-upstream-content" not in caplog.text + response.get_data(as_text=True)


def test_paid_payload_preserves_full_approved_menu(monkeypatch, reserve_usage):
    manifest = json.loads((Path(__file__).resolve().parents[1] /
                           "database/railway_full_menu.json").read_text(encoding="utf-8"))
    prices = {row["name"]: row for row in manifest["effective_prices"]}
    menu = []
    for number, row in enumerate(manifest["items"], 1):
        price = prices[row["name"]]
        menu.append({
            "menu_item_id": number, "name": row["name"], "category_name": row["category"],
            "description": row["description"], "price": price["price"],
            "display_price_label": price["label"], "is_market_price": price["market"],
            "price_options": [{"specification": spec, "price": value}
                              for spec, value in price["options"]],
        })
    create = Mock(return_value=SimpleNamespace(output_text='{"items":[],"reason":""}'))
    client = _formal_test_client(monkeypatch, create, OPENAI_MAX_OUTPUT_TOKENS=1600)
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", lambda: menu)
    request = {**_request_payload(), "message": "\U0001f951" * 500,
               "preferences": ["\U0001f951" * 40] * 12, "dietary_needs": ["\U0001f951" * 40] * 12}
    # Browser JSON.stringify sends UTF-8 characters without ASCII escaping.
    assert client.post("/api/ai/recommendations", data=json.dumps(request, ensure_ascii=False).encode(),
                       content_type="application/json").status_code == 200
    sent = create.call_args.kwargs
    assert sent["max_output_tokens"] == 1600 and sent["truncation"] == "disabled"
    assert sent["text"]["format"]["strict"] is True
    assert [row["menu_item_id"] for row in json.loads(sent["input"][1]["content"])["menu_items"]] == list(range(1, 61))
    reserve_usage.assert_called_once()


def test_sdk_client_disables_retries_and_retains_original_timeout(monkeypatch):
    client = Mock()
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=client))
    with create_app(OpenAIConfig).app_context():
        AiRecommendationService._create_openai_client()
    client.assert_called_once_with(api_key="test-key", timeout=20.0, max_retries=0)


def test_body_cap_runs_before_csrf_form_parsing(monkeypatch):
    app = create_app(BaseAIConfig)
    app.config["WTF_CSRF_ENABLED"] = True
    peek = Mock(side_effect=AssertionError("CSRF must not parse oversized forms"))
    monkeypatch.setattr(csrf, "_get_csrf_token", peek)
    client = app.test_client()
    assert client.post("/api/ai/recommendations", data=b"x" * 16385,
                       content_type="application/x-www-form-urlencoded").status_code == 413
    assert client.post("/api/ai/recommendations", data=b"x=1",
                       content_type="application/x-www-form-urlencoded").status_code == 415
    peek.assert_not_called()


@pytest.mark.parametrize("limit_delta, expected", [(0, 200), (1, 413)])
@pytest.mark.parametrize("omit_length", [False, True])
def test_body_reader_limits_bytes_with_or_without_content_length(
    monkeypatch, limit_delta, expected, omit_length,
):
    body = json.dumps(_request_payload()).encode()
    raw = body + b" " * (16384 - len(body) + limit_delta)
    if omit_length and limit_delta:
        raw += b" " * 4096
    handler = Mock(return_value={"ok": True})
    monkeypatch.setattr(AiRecommendationService, "build_recommendation", handler)
    stream = BytesIO(raw)
    overrides = {"wsgi.input": stream}
    if omit_length:
        overrides.update({"CONTENT_LENGTH": None, "wsgi.input_terminated": True})
    client = create_app(BaseAIConfig).test_client()
    response = client.post("/api/ai/recommendations", data=raw, content_type="application/json",
                           environ_overrides=overrides)
    assert response.status_code == expected
    assert stream.tell() <= 16385
    assert handler.call_count == (1 if expected == 200 else 0)


@pytest.mark.parametrize("raw", [b"[]", b"{not-json}", b'"\xff"'])
def test_body_requires_valid_json_object(monkeypatch, raw):
    handler = Mock()
    monkeypatch.setattr(AiRecommendationService, "build_recommendation", handler)
    client = create_app(BaseAIConfig).test_client()
    assert client.post("/api/ai/recommendations", data=raw,
                       content_type="application/json").status_code == 400
    handler.assert_not_called()


def test_unframed_body_is_rejected_without_reading_it(monkeypatch):
    handler = Mock()
    monkeypatch.setattr(AiRecommendationService, "build_recommendation", handler)
    raw = BytesIO(json.dumps(_request_payload()).encode())
    response = create_app(BaseAIConfig).test_client().post(
        "/api/ai/recommendations", content_type="application/json",
        environ_overrides={"CONTENT_LENGTH": None, "wsgi.input": raw},
    )
    assert response.status_code == 411
    assert raw.tell() == 0
    handler.assert_not_called()


def test_numeric_limits_apply_before_integer_expansion(monkeypatch, reserve_usage):
    create = Mock()
    client = _formal_test_client(monkeypatch, create)
    response = client.post("/api/ai/recommendations", json={**_request_payload(), "budget": "1e100000000"})
    assert response.status_code == 400
    reserve_usage.assert_not_called()
    create.assert_not_called()


@pytest.mark.parametrize(("trust", "cidrs", "real_ip", "expected"), [
    (False, "10.0.0.0/8", "198.51.100.12", "10.1.2.3"),
    (True, "", "198.51.100.12", "10.1.2.3"),
    (True, "0.0.0.0/0", "198.51.100.12", "10.1.2.3"),
    (True, "192.0.2.0/24", "198.51.100.12", "10.1.2.3"),
    (True, "10.0.0.0/8", "198.51.100.12", "198.51.100.12"),
    (True, "10.0.0.0/8", "2001:0DB8:0:0::1", "2001:db8::1"),
    (True, "10.0.0.0/8", "198.51.100.12, 198.51.100.13", "10.1.2.3"),
    (True, "10.0.0.0/8, invalid", "198.51.100.12", "10.1.2.3"),
])
def test_ai_only_trusts_single_ip_from_confirmed_peer(monkeypatch, trust, cidrs, real_ip, expected):
    app = create_app(BaseAIConfig)
    app.config.update(TRUST_PROXY_HEADERS=True, AI_TRUST_RAILWAY_REAL_IP=trust,
                      AI_TRUSTED_PROXY_CIDRS=cidrs)
    handler = Mock(return_value={"ok": True})
    monkeypatch.setattr(AiRecommendationService, "build_recommendation", handler)
    response = app.test_client().post(
        "/api/ai/recommendations", json=_request_payload(),
        headers={"X-Real-IP": real_ip, "X-Forwarded-For": "203.0.113.55"},
        environ_overrides={"REMOTE_ADDR": "10.1.2.3"},
    )
    assert response.status_code == 200
    assert handler.call_args.kwargs["client_ip"] == expected


def test_forged_x_forwarded_for_does_not_change_ip_bucket(monkeypatch):
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", _fake_menu_items)
    client = create_app(BaseAIConfig).test_client()
    for number in range(1, 7):
        response = client.post("/api/ai/recommendations", json=_request_payload(),
                               headers={"X-Forwarded-For": f"192.0.2.{number}"})
        assert response.status_code == (200 if number < 6 else 429)


def test_session_rate_limit_across_different_peers(monkeypatch):
    monkeypatch.setattr(MenuService, "list_ai_recommendable_items", _fake_menu_items)
    client = create_app(BaseAIConfig).test_client()
    for number in range(1, 22):
        response = client.post("/api/ai/recommendations", json=_request_payload(),
                               environ_overrides={"REMOTE_ADDR": f"192.0.2.{number}"})
        assert response.status_code == (200 if number < 21 else 429)
