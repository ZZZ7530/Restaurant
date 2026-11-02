# 檔案用途註記：
# 這個檔案是 Restaurant AI 推薦功能的 Flask API route，負責接收前端 POST 來的 JSON 需求並回傳 JSON 結果。
# 在整體資料流中，它位於 ai_recommendation.js 和 AiRecommendationService 之間，是前端與 AI 後端邏輯的入口。
# 主要串接 app/static/js/ai_recommendation.js、app/services/ai_recommendation_service.py、app/__init__.py 的 Blueprint 註冊。
# 使用者在 AI 推薦助手送出表單時，瀏覽器會呼叫 /api/ai/recommendations 進入這個檔案。
# 口試重點：Route 不直接做推薦，而是讀取 request JSON、交給 Service，並把成功或錯誤包成 jsonify 回前端。
import secrets

from flask import Blueprint, jsonify, request, session

from app.services.ai_recommendation_service import (
    AIRateLimitError,
    AIUnavailableError,
    AiRecommendationService,
)


ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")


@ai_bp.post("/recommendations")
def recommendations():
    session.setdefault("ai_rate_id", secrets.token_urlsafe(16))
    try:
        result = AiRecommendationService.build_recommendation(
            request.get_json(silent=True) or {},
            client_ip=request.headers.get("X-Forwarded-For", request.remote_addr),
            session_id=session["ai_rate_id"],
        )
    except AIRateLimitError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 429
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400
    except AIUnavailableError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 503

    return jsonify(result)
