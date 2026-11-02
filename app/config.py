# 檔案用途註記：
# 這個檔案是 Restaurant 專案的設定中心，負責從環境變數讀取 Flask、MySQL、LINE、OpenAI 與上傳路徑等設定。
# 在 AI 推薦資料流中，它提供 OPENAI_API_KEY、OPENAI_MODEL、OPENAI_API_BASE_URL 與 AI_MOCK_MODE 給 AiRecommendationService 使用。
# 主要串接 app/__init__.py 載入設定、app/repositories/db.py 的資料庫連線，以及 app/services/ai_recommendation_service.py。
# 使用者呼叫 AI 推薦、資料庫功能或桌邊 QR Code URL 相關功能時，程式會依這裡的設定決定實際行為。
# 口試重點：OpenAI 金鑰和模型不寫死在程式中，而是從環境變數讀取；AI_MOCK_MODE 可切換成不呼叫 OpenAI 的模式。
import os
import secrets

from dotenv import load_dotenv


load_dotenv()


def _get_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_debug(environment):
    if environment == "production":
        return False
    return _get_bool("FLASK_DEBUG", default=environment == "development")


def _get_positive_int(name, default):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def _get_secret_key(environment):
    secret_key = os.getenv("SECRET_KEY")
    weak_values = {
        "",
        "dev-secret-key",
        "change-this-secret-key",
        "secret",
        "changeme",
    }

    if secret_key and secret_key.strip() not in weak_values:
        return secret_key

    if environment == "production":
        raise RuntimeError("SECRET_KEY must be set to a strong value in production.")

    return secrets.token_urlsafe(32)


class Config:
    FLASK_ENV = os.getenv("FLASK_ENV", "production").strip().lower()
    IS_PRODUCTION = FLASK_ENV == "production"
    DEBUG = _get_debug(FLASK_ENV)
    SECRET_KEY = _get_secret_key(FLASK_ENV)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE = _get_bool("SESSION_COOKIE_SECURE", default=IS_PRODUCTION)
    TRUST_PROXY_HEADERS = _get_bool("TRUST_PROXY_HEADERS", default=IS_PRODUCTION)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_HEADERS = ["X-CSRFToken"]
    WTF_CSRF_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
    WTF_CSRF_SSL_STRICT = IS_PRODUCTION

    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "traditional_restaurant")
    MYSQL_CHARSET = os.getenv("MYSQL_CHARSET", "utf8mb4")
    MYSQL_COLLATION = os.getenv("MYSQL_COLLATION", "utf8mb4_unicode_ci")
    MYSQL_CONNECT_TIMEOUT = _get_positive_int("MYSQL_CONNECT_TIMEOUT", 10)
    MYSQL_TIME_ZONE = os.getenv("MYSQL_TIME_ZONE", "").strip()
    MYSQL_URI = (
        f"mysql+mysqlconnector://{MYSQL_USER}:{MYSQL_PASSWORD}@"
        f"{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}"
        f"?charset={MYSQL_CHARSET}&collation={MYSQL_COLLATION}"
    )

    RESTAURANT_NAME = os.getenv("RESTAURANT_NAME", "上漁港活海產")
    TABLE_ORDER_BASE_URL = os.getenv("TABLE_ORDER_BASE_URL", "http://127.0.0.1:5000")
    LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")
    LINE_CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET", "")
    LINE_USER_ID = os.getenv("LINE_USER_ID", "")
    LINE_GROUP_ID = os.getenv("LINE_GROUP_ID", "")
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "")
    OPENAI_API_BASE_URL = os.getenv("OPENAI_API_BASE_URL", "")
    AI_MOCK_MODE = os.getenv("AI_MOCK_MODE", "false").lower() == "true"
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "uploads/menu")
    RAILWAY_DEMO_BOOTSTRAP = _get_bool("RAILWAY_DEMO_BOOTSTRAP", default=False)
