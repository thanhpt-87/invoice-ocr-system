"""
File utility helpers.

Responsible for:
- Generating safe, unique file paths
- Validating uploads (size, MIME type)
- Cleaning up temporary artefacts
"""

from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Permitted MIME types for uploaded documents
ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset(
    {"application/pdf", "application/x-pdf"}
)


class FileValidationError(ValueError):
    """Raised when an uploaded file fails validation."""


def generate_job_id() -> str:
    """Return a new UUID4 string to identify a processing job."""
    return str(uuid.uuid4())


def get_upload_path(upload_dir: str, job_id: str, original_filename: str) -> Path:
    """
    Build a deterministic, safe file path for an uploaded PDF.

    The job_id prefix guarantees uniqueness; the original filename is
    preserved (sanitised) for debugging convenience.

    Args:
        upload_dir:        Base directory for uploads.
        job_id:            UUID of the current job.
        original_filename: The filename provided by the client.

    Returns:
        Absolute Path object where the file should be written.
    """
    safe_name = Path(original_filename).name.replace(" ", "_")
    return Path(upload_dir) / f"{job_id}_{safe_name}"


def get_output_path(output_dir: str, job_id: str) -> Path:
    """
    Build the path for the generated Excel file.

    Args:
        output_dir: Base directory for outputs.
        job_id:     UUID of the current job.

    Returns:
        Absolute Path object for the .xlsx file.
    """
    return Path(output_dir) / f"{job_id}_invoice_items.xlsx"


def validate_pdf_upload(
    filename: str,
    content_type: Optional[str],
    file_size: int,
    max_bytes: int,
) -> None:
    """
    Validate an incoming file upload.

    Raises:
        FileValidationError: If the file fails any validation check.
    """
    if not filename.lower().endswith(".pdf"):
        raise FileValidationError(
            "Only PDF files are accepted. "
            f"Received filename: '{filename}'"
        )

    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
        logger.warning(
            "Unexpected content-type '%s' for file '%s' — proceeding cautiously.",
            content_type,
            filename,
        )

    if file_size > max_bytes:
        limit_mb = max_bytes / (1024 * 1024)
        actual_mb = file_size / (1024 * 1024)
        raise FileValidationError(
            f"File size {actual_mb:.1f} MB exceeds the {limit_mb:.0f} MB limit."
        )


def cleanup_file(path: Path | str) -> None:
    """
    Silently remove a file if it exists.

    Args:
        path: File path to remove.
    """
    try:
        os.remove(path)
        logger.debug("Cleaned up file: %s", path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning("Could not remove file %s: %s", path, exc)


def ensure_directories(*dirs: str) -> None:
    """Create one or more directories (including parents) if absent."""
    for directory in dirs:
        Path(directory).mkdir(parents=True, exist_ok=True)
