import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

DEFAULT_JWT_SECRET = "dev-only-change-me"


def normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs for SQLAlchemy + psycopg while leaving SQLite intact."""
    cleaned = (url or "").strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://"):]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://"):]
    return cleaned


def _parse_csv_env(name: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


def validate_production_config(env: str, jwt_secret: str) -> None:
    """Fail fast in production if JWT_SECRET is missing, default, placeholder, or too short."""
    if env.strip().lower() != "production":
        return
    secret = (jwt_secret or "").strip()
    if (
        not secret
        or secret == DEFAULT_JWT_SECRET
        or "replace-with" in secret.lower()
        or len(secret) < 16
    ):
        raise RuntimeError(
            "Production startup refused: set a strong random JWT_SECRET (at least 16 characters) "
            "when ENV=production."
        )


ENV = os.getenv("ENV", "development").strip().lower()
DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///./twiggy.db"))
JWT_SECRET = os.getenv("JWT_SECRET", DEFAULT_JWT_SECRET)
validate_production_config(ENV, JWT_SECRET)

TOKEN_TTL_MINUTES = int(os.getenv("TOKEN_TTL_MINUTES", "1440"))
CONFIRMATION_TTL_SECONDS = int(os.getenv("CONFIRMATION_TTL_SECONDS", "300"))
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://localhost:8001/mcp")
MCP_HOST = os.getenv("MCP_HOST", "0.0.0.0")
MCP_PORT = int(os.getenv("MCP_PORT", os.getenv("PORT", "8001")))
MCP_ALLOWED_HOSTS = _parse_csv_env("MCP_ALLOWED_HOSTS")
MCP_ALLOWED_ORIGINS = _parse_csv_env("MCP_ALLOWED_ORIGINS")
RENDER_EXTERNAL_HOSTNAME = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
AGENT_MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "8"))
AGENT_TIMEOUT_SECONDS = float(os.getenv("AGENT_TIMEOUT_SECONDS", "60"))
