"""Application configuration classes for ClaimTrack."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _normalize_database_url(url: str | None, default_sqlite_path: Path) -> str:
    """Return a SQLAlchemy-compatible database URI.

    Defaults to a local SQLite file in development, while supporting
    PostgreSQL connection strings via the DATABASE_URL environment variable.
    """
    if not url:
        return f"sqlite:///{default_sqlite_path.as_posix()}"
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


class Config:
    """Base configuration shared across all environments."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # File upload settings (used when receipt/invoice uploads are added)
    UPLOAD_FOLDER = str(BASE_DIR / "uploads")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB max upload size
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}

    # Secure session cookie defaults
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class DevelopmentConfig(Config):
    """Local development configuration using SQLite by default."""

    DEBUG = True
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.environ.get("DATABASE_URL"),
        BASE_DIR / "instance" / "claimtrack_dev.db",
    )


class TestingConfig(Config):
    """Automated testing configuration using an in-memory SQLite database."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


class ProductionConfig(Config):
    """Production configuration requiring explicit SECRET_KEY and DATABASE_URL."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.environ.get("DATABASE_URL"),
        BASE_DIR / "instance" / "claimtrack.db",
    )


CONFIG_BY_NAME = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
