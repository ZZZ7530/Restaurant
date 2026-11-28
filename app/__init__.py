from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import Config
from app.extensions import csrf
from app.routes.admin_routes import admin_bp
from app.routes.ai_routes import ai_bp, check_ai_request_body
from app.routes.order_routes import order_bp
from app.routes.public_routes import public_bp
from app.routes.reservation_routes import reservation_bp


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)
    app.before_request(check_ai_request_body)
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
