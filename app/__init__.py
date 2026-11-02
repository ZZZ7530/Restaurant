# 檔案用途註記：
# 這個檔案是 Restaurant Flask 專案的 app 組裝入口，負責建立 Flask app。
# 它會載入 app.config.Config，並註冊前台、訂位、訂單、後台、AI 等 Blueprint routes。
# 在整體資料流中，它位於瀏覽器請求進入 Flask 後、分派到各功能 route 之前。
# 主要串接 app/config.py，以及 app/routes/ 底下的 public_routes、reservation_routes、order_routes、admin_routes、ai_routes。
# 使用者打開首頁、菜單、訂位、點餐、後台或 AI 推薦 API 時，都會先經過這個 app 註冊出的路由系統。
# 口試重點：create_app() 會建立 app、載入設定、註冊 Blueprint。
# 口試重點：context_processor 讓所有 Jinja2 template 都能使用 restaurant_name。

from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import Config
from app.extensions import csrf
from app.routes.admin_routes import admin_bp
from app.routes.ai_routes import ai_bp
from app.routes.order_routes import order_bp
from app.routes.public_routes import public_bp
from app.routes.reservation_routes import reservation_bp


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)
    csrf.init_app(app)

    if app.config.get("TRUST_PROXY_HEADERS"):
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=0,
            x_proto=1,
            x_host=0,
            x_port=0,
            x_prefix=0,
        )

    app.register_blueprint(public_bp)
    app.register_blueprint(reservation_bp)
    app.register_blueprint(order_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(ai_bp)

    @app.context_processor
    def inject_brand():
        return {"restaurant_name": app.config["RESTAURANT_NAME"]}

    @app.errorhandler(ValueError)
    def handle_value_error(error):
        return jsonify({"error": str(error)}), 400

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        message = "表單驗證已失效，請重新整理頁面後再試。"
        json_endpoints = {
            "/reservations",
            "/orders",
            "/orders/dine-in",
            "/api/ai/recommendations",
        }
        if request.is_json or request.path in json_endpoints:
            return jsonify({"ok": False, "error": message, "message": message}), 400
        return render_template("errors/csrf_error.html", message=message), 400

    return app
