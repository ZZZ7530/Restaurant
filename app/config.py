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


def _get_ai_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return None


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
    AI_DAILY_API_LIMIT = _get_ai_int("AI_DAILY_API_LIMIT", 50)
    OPENAI_MAX_OUTPUT_TOKENS = _get_ai_int("OPENAI_MAX_OUTPUT_TOKENS", 2000)
    AI_REQUEST_MAX_BYTES = _get_ai_int("AI_REQUEST_MAX_BYTES", 16384)
    OPENAI_MAX_PAYLOAD_BYTES = _get_ai_int("OPENAI_MAX_PAYLOAD_BYTES", 65536)
    AI_TRUST_RAILWAY_REAL_IP = _get_bool("AI_TRUST_RAILWAY_REAL_IP")
    AI_TRUSTED_PROXY_CIDRS = os.getenv("AI_TRUSTED_PROXY_CIDRS", "")
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "uploads/menu")
    RAILWAY_DEMO_BOOTSTRAP = _get_bool("RAILWAY_DEMO_BOOTSTRAP", default=False)
