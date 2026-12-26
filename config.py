import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _build_database_url():
    """Build SQLAlchemy database URI from DATABASE_URL or individual MySQL env vars."""
    explicit_url = os.environ.get("DATABASE_URL", "").strip()
    if explicit_url:
        # Normalize mysql:// to mysql+pymysql://
        if explicit_url.startswith("mysql://"):
            explicit_url = explicit_url.replace("mysql://", "mysql+pymysql://", 1)
        return explicit_url

    mysql_host = os.environ.get("MYSQL_HOST", "").strip()
    if mysql_host:
        mysql_user = os.environ.get("MYSQL_USER", "root")
        mysql_password = os.environ.get("MYSQL_PASSWORD", "")
        mysql_port = os.environ.get("MYSQL_PORT", "3306")
        mysql_db = os.environ.get("MYSQL_DB", "quizpulse_db")
        return f"mysql+pymysql://{mysql_user}:{mysql_password}@{mysql_host}:{mysql_port}/{mysql_db}?charset=utf8mb4"

    # Safe local development / Vercel serverless fallback when MySQL is not yet configured
    if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return "sqlite:////tmp/quizpulse_dev.db"
    instance_dir = os.path.join(BASE_DIR, "instance")
    os.makedirs(instance_dir, exist_ok=True)
    return f"sqlite:///{os.path.join(instance_dir, 'quizpulse_dev.db')}"


class Config:
    APP_NAME = "QuizPulse AI"
    APP_TAGLINE = "Don't Just Measure Marks. Understand Learning."
    SECRET_KEY = os.environ.get("SECRET_KEY") or os.urandom(32).hex()
    SQLALCHEMY_DATABASE_URI = _build_database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Session & CSRF Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600 * 4

    # Configurable LLM Integration
    LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "openai_compatible").strip().lower()
    LLM_API_KEY = os.environ.get("LLM_API_KEY", "").strip()
    LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini").strip()
    LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    LLM_TIMEOUT_SECONDS = int(os.environ.get("LLM_TIMEOUT_SECONDS", "30"))

    # ML Guards
    ML_MIN_TRAINING_RECORDS = int(os.environ.get("ML_MIN_TRAINING_RECORDS", "20"))

    # Upload / Pagination defaults
    ITEMS_PER_PAGE = 20
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    LLM_API_KEY = ""
    ML_MIN_TRAINING_RECORDS = 15


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
