import os
from dotenv import load_dotenv

load_dotenv()


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
    # 模型供应商保持可配置；LLM_PROVIDER=none 时仅使用确定性解析与检索。
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "none")
    MODEL_NAME = os.getenv("MODEL_NAME", "")
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
    LLM_API_KEY_ENV = os.getenv("LLM_API_KEY_ENV", "")
    ENABLE_REASONING = _as_bool(os.getenv("ENABLE_REASONING"), False)
    LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "45"))
    LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "512"))
    # DashScope is the production default. ``local_hash`` supports fully local
    # synthetic-data evaluation when an embedding-provider key is unavailable.
    EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "dashscope")
    # 开箱即用的本地默认值；生产环境可通过同一变量切换到 MySQL。
    MYSQL_URL = os.getenv("MYSQL_URL", "sqlite:///./course_db.sqlite")
    CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", "./chroma_data")
    RAG_MIN_RELEVANCE = float(os.getenv("RAG_MIN_RELEVANCE", "0.35"))
    RATE_LIMIT_ENABLED = _as_bool(os.getenv("RATE_LIMIT_ENABLED"), True)
    CHAT_RATE_LIMIT_PER_MINUTE = int(os.getenv("CHAT_RATE_LIMIT_PER_MINUTE", "10"))
    RAG_CACHE_TTL_SECONDS = int(os.getenv("RAG_CACHE_TTL_SECONDS", "300"))
    IDEMPOTENCY_TTL_SECONDS = int(os.getenv("IDEMPOTENCY_TTL_SECONDS", "86400"))
    KNOWLEDGE_REVIEW_SLA_HOURS = int(os.getenv("KNOWLEDGE_REVIEW_SLA_HOURS", "12"))
    INTEGRATION_TOKEN = os.getenv("INTEGRATION_TOKEN", "")
    ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
    USER_AUTH_SECRET = os.getenv("USER_AUTH_SECRET", "")
    REQUIRE_USER_AUTH = _as_bool(os.getenv("REQUIRE_USER_AUTH"), False)
    MAX_HISTORY_UPLOAD_MB = int(os.getenv("MAX_HISTORY_UPLOAD_MB", "10"))
    HISTORY_OCR_ENDPOINT = os.getenv("HISTORY_OCR_ENDPOINT", "")
    HISTORY_OCR_API_KEY = os.getenv("HISTORY_OCR_API_KEY", "")
    FEATURE_COURSE_PLANNING = _as_bool(os.getenv("FEATURE_COURSE_PLANNING"), True)
    FEATURE_ACADEMIC_HISTORY = _as_bool(os.getenv("FEATURE_ACADEMIC_HISTORY"), True)
    FEATURE_SCHEDULE_CONFLICT = _as_bool(os.getenv("FEATURE_SCHEDULE_CONFLICT"), False)
    FEATURE_COURSE_FEEDBACK = _as_bool(os.getenv("FEATURE_COURSE_FEEDBACK"), False)
    FEATURE_STUDENT_REVIEW_RAG = _as_bool(os.getenv("FEATURE_STUDENT_REVIEW_RAG"), False)
    CRAWL_NOTICE_URLS = [u.strip() for u in os.getenv("CRAWL_NOTICE_URLS", "").split(",") if u.strip()]
    CRAWL_FORUM_URLS = [u.strip() for u in os.getenv("CRAWL_FORUM_URLS", "").split(",") if u.strip()]
    
settings = Settings()
