"""
Job Service — coordinates file persistence and task dispatch.

This module is the single boundary between the API layer and the Celery
worker layer.  Routes never import from ``workers`` directly; instead they
call this service.  This eliminates:

  * Deferred imports used to work around circular-import issues.
  * Celery-state translation logic scattered inside route handlers.
  * File-write I/O living in the HTTP request handler.

Responsibilities:
  - Persist an uploaded PDF to the upload directory.
  - Enqueue a processing job and return its ID.
  - Translate Celery task states to domain ``JobStatus`` values.
  - Look up job results.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import aiofiles

from app.config import Settings
from app.models.invoice_model import JobStatus, JobStatusResponse
from app.utils.file_utils import generate_job_id, get_upload_path

logger = logging.getLogger(__name__)

# Mapping from Celery task states to domain job statuses.
# Kept here — not in the route — because it is business logic, not HTTP logic.
_CELERY_STATE_MAP: dict[str, JobStatus] = {
    "PENDING":  JobStatus.QUEUED,
    "STARTED":  JobStatus.PROCESSING,
    "PROGRESS": JobStatus.PROCESSING,
    "RETRY":    JobStatus.PROCESSING,
    "SUCCESS":  JobStatus.DONE,
    "FAILURE":  JobStatus.FAILED,
    "REVOKED":  JobStatus.FAILED,
}


class JobService:
    """Coordinates upload persistence and Celery task lifecycle queries."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    # ──────────────────────────────────────────────────────────────────────────
    # Upload & dispatch
    # ──────────────────────────────────────────────────────────────────────────

    async def save_and_enqueue(
        self,
        file_content: bytes,
        original_filename: str,
    ) -> str:
        """
        Persist the PDF bytes to disk and enqueue an OCR processing job.

        Args:
            file_content:      Raw bytes of the uploaded PDF.
            original_filename: Client-provided filename (sanitised internally).

        Returns:
            The job ID string (UUID4).
        """
        job_id = generate_job_id()
        upload_path = get_upload_path(
            self._settings.upload_dir, job_id, original_filename
        )

        await self._write_file(upload_path, file_content)

        logger.info(
            "Saved upload '%s' → '%s' (job_id=%s, %.1f KB)",
            original_filename,
            upload_path.name,
            job_id,
            len(file_content) / 1024,
        )

        self._dispatch_task(job_id, str(upload_path), original_filename)
        return job_id

    # ──────────────────────────────────────────────────────────────────────────
    # Status lookup
    # ──────────────────────────────────────────────────────────────────────────

    def get_status(self, job_id: str) -> JobStatusResponse:
        """
        Retrieve the current status of a processing job.

        Translates Celery's internal task state into the domain
        ``JobStatus`` enum.  Route handlers receive a clean domain object
        with no knowledge of Celery internals.

        Args:
            job_id: UUID of the job, also used as the Celery task ID.

        Returns:
            A populated ``JobStatusResponse``.
        """
        from workers.worker import celery_app  # imported here to keep workers decoupled from app at import time

        result = celery_app.AsyncResult(job_id)
        job_status = _CELERY_STATE_MAP.get(result.state, JobStatus.QUEUED)

        error_msg: Optional[str] = None
        item_count: Optional[int] = None

        if result.state == "FAILURE":
            error_msg = str(result.result)
        elif result.state == "SUCCESS" and isinstance(result.result, dict):
            item_count = result.result.get("item_count")

        return JobStatusResponse(
            job_id=job_id,
            status=job_status,
            error=error_msg,
            item_count=item_count,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    async def _write_file(path: Path, content: bytes) -> None:
        """Write bytes to *path* asynchronously."""
        async with aiofiles.open(path, "wb") as fh:
            await fh.write(content)

    @staticmethod
    def _dispatch_task(
        job_id: str,
        pdf_path: str,
        original_filename: str,
    ) -> None:
        """Send the OCR task to the Celery queue."""
        from workers.worker import process_invoice_task  # deferred to avoid circular import at module load

        process_invoice_task.delay(
            job_id=job_id,
            pdf_path=pdf_path,
            original_filename=original_filename,
        )
        logger.debug("Enqueued OCR task job_id=%s", job_id)
