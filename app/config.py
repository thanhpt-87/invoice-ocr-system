"""
Application configuration.

All settings are driven by environment variables (with sensible defaults),
making the app fully configurable via Docker / .env files.

``get_settings()`` is a pure, side-effect-free factory cached with
``@lru_cache``.  Storage directory initialisation is the responsibility of
the application lifespan (``app/main.py``), not of this module.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central settings object.  Values are read from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ── Application ────────────────────────────────────────────────────────────
    app_name: str = "Invoice OCR Extractor"
    app_version: str = "1.0.0"
    debug: bool = False
    log_level: str = "INFO"

    # ── Storage ────────────────────────────────────────────────────────────────
    upload_dir: str = "storage/uploads"
    output_dir: str = "storage/outputs"
    max_upload_size_mb: int = 20  # Maximum PDF size in megabytes

    # ── Redis / Celery ─────────────────────────────────────────────────────────
    redis_url: str = "redis://redis:6379/0"
    celery_task_serializer: str = "json"
    celery_result_expires: int = 3600  # seconds

    # ── OCR ────────────────────────────────────────────────────────────────────
    ocr_language: str = "en"
    ocr_use_gpu: bool = False

    # ── PDF Processing ─────────────────────────────────────────────────────────
    pdf_dpi: int = 300  # Higher DPI = better OCR accuracy

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return a cached, immutable Settings instance.

    Pure function — no side effects.  Callers that need storage directories
    to exist must call ``file_utils.ensure_directories`` themselves.
    """
    return Settings()
