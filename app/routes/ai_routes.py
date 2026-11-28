import json
import secrets
from ipaddress import ip_address, ip_network

from flask import Blueprint, current_app, g, jsonify, request, session
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge

from app.services.ai_recommendation_service import (
    AIDailyLimitError,
    AIRateLimitError,
    AIUnavailableError,
    AiRecommendationService,
)


ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")


def check_ai_request_body():
    if request.endpoint != "ai.recommendations" or request.method != "POST":
        return

    limit = current_app.config.get("AI_REQUEST_MAX_BYTES", 16384)
    if type(limit) is not int or limit <= 0:
        return jsonify(ok=False, message="AI 推薦目前暫時無法使用"), 503
    length = request.content_length
    if length is not None and length > limit:
        return jsonify(ok=False, message="AI 推薦請求內容過大"), 413
    if not request.is_json:
        return jsonify(ok=False, message="AI 推薦請求必須使用 JSON"), 415
    if length is None and not request.environ.get("wsgi.input_terminated"):
        return jsonify(ok=False, message="無法確認 AI 推薦請求長度"), 411

    try:
        body = bytearray()
        while len(body) <= limit:
            chunk = request.stream.read(limit + 1 - len(body))
            if not chunk:
                break
            body.extend(chunk)
        if len(body) > limit:
            return jsonify(ok=False, message="AI 推薦請求內容過大"), 413
        payload = json.loads(body.decode("utf-8"))
    except RequestEntityTooLarge:
        return jsonify(ok=False, message="AI 推薦請求內容過大"), 413
    except (BadRequest, ValueError, RecursionError):
        return jsonify(ok=False, message="AI 推薦請求格式不正確"), 400
    if not isinstance(payload, dict):
        return jsonify(ok=False, message="AI 推薦請求格式不正確"), 400
    g.ai_payload = payload


def _ip_address(value):
    if not value or "%" in value:
        return None
    try:
        address = ip_address(value.strip())
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def _client_ip():
    peer = _ip_address(request.remote_addr)
    fallback = str(peer) if peer is not None else "unknown"
    if not (
        peer is not None
        and current_app.config.get("TRUST_PROXY_HEADERS")
        and current_app.config.get("AI_TRUST_RAILWAY_REAL_IP") is True
    ):
        return fallback
    try:
        networks = [
            ip_network(value.strip(), strict=True)
            for value in current_app.config.get("AI_TRUSTED_PROXY_CIDRS", "").split(",")
            if value.strip()
        ]
    except ValueError:
        return fallback
    if any(network.prefixlen == 0 for network in networks):
        return fallback
    if any(peer in network for network in networks):
        address = _ip_address(request.headers.get("X-Real-IP"))
        if address is not None:
            return str(address)
    return fallback


@ai_bp.post("/recommendations")
def recommendations():
    session.setdefault("ai_rate_id", secrets.token_urlsafe(16))
    try:
        result = AiRecommendationService.build_recommendation(
            g.ai_payload,
            client_ip=_client_ip(),
            session_id=session["ai_rate_id"],
        )
    except AIDailyLimitError as exc:
        return jsonify(ok=False, message=str(exc)), 429, {"Retry-After": str(exc.retry_after)}
    except AIRateLimitError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 429
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400
    except AIUnavailableError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 503

    return jsonify(result)
