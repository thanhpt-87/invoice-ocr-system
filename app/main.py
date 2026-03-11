"""
FastAPI application factory.

Configures:
    - Logging
    - CORS (permissive for local dev; tighten for production)
    - API router
    - Startup / shutdown lifecycle hooks

Storage directory initialisation is the single responsibility of the
lifespan hook here.  ``config.get_settings`` is kept side-effect-free.
"""

from __future__ import annotations

import logging
import logging.config
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import get_settings
from app.utils.file_utils import ensure_directories


def _configure_logging(log_level: str) -> None:
    """Set up structured logging with a consistent format."""
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {
                    "format": (
                        "%(asctime)s | %(levelname)-8s | "
                        "%(name)s:%(lineno)d | %(message)s"
                    ),
                    "datefmt": "%Y-%m-%d %H:%M:%S",
                }
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "default",
                    "stream": "ext://sys.stdout",
                }
            },
            "root": {
                "level": log_level.upper(),
                "handlers": ["console"],
            },
        }
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan — single place for startup and teardown."""
    settings = get_settings()
    _configure_logging(settings.log_level)

    logger = logging.getLogger(__name__)
    logger.info("Starting %s v%s", settings.app_name, settings.app_version)

    # Sole place responsible for guaranteeing storage directories exist.
    ensure_directories(settings.upload_dir, settings.output_dir)
    logger.info(
        "Storage ready — uploads: '%s'  outputs: '%s'",
        settings.upload_dir,
        settings.output_dir,
    )

    yield  # Application serves requests here.

    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    """Construct and return the FastAPI application instance."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Extract table data from scanned PDF invoices and export to Excel. "
            "Upload a PDF → background OCR → download structured .xlsx."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Restrict in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(router)

    return app


# Module-level app instance (used by Uvicorn)
app = create_app()
