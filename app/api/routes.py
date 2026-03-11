"""
API Routes — HTTP boundary only.

Each handler is responsible for exactly three things:
  1. Parse / validate the HTTP request.
  2. Call the appropriate service.
  3. Return an HTTP response.

No business logic, no file I/O, no Celery imports belong here.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.models.invoice_model import JobStatusResponse, UploadResponse
from app.services.job_service import JobService
from app.utils.file_utils import FileValidationError, get_output_path, validate_pdf_upload

logger = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory="templates")


# ──────────────────────────────────────────────────────────────────────────────
# UI
# ──────────────────────────────────────────────────────────────────────────────


@router.get("/", include_in_schema=False)
async def index(request: Request):
    """Render the upload interface."""
    return templates.TemplateResponse("index.html", {"request": request})


# ──────────────────────────────────────────────────────────────────────────────
# API
# ──────────────────────────────────────────────────────────────────────────────


@router.post(
    "/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a PDF invoice for OCR processing",
)
async def upload_invoice(file: UploadFile) -> UploadResponse:
    """
    Accept a PDF upload, persist it, and enqueue a background OCR job.

    - **file**: PDF invoice (multipart/form-data)

    Returns the job ID for polling status and downloading results.
    """
    settings = get_settings()
    content = await file.read()

    try:
        validate_pdf_upload(
            filename=file.filename or "upload.pdf",
            content_type=file.content_type,
            file_size=len(content),
            max_bytes=settings.max_upload_size_bytes,
        )
    except FileValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    job_id = await JobService(settings).save_and_enqueue(
        file_content=content,
        original_filename=file.filename or "invoice.pdf",
    )
    return UploadResponse(job_id=job_id)


@router.get(
    "/status/{job_id}",
    response_model=JobStatusResponse,
    summary="Check the status of a processing job",
)
async def get_job_status(job_id: str) -> JobStatusResponse:
    """
    Return the current status of an OCR job.

    Possible values: ``queued``, ``processing``, ``done``, ``failed``.
    """
    return JobService(get_settings()).get_status(job_id)


@router.get(
    "/download/{job_id}",
    summary="Download the generated Excel file",
    response_class=FileResponse,
)
async def download_result(job_id: str):
    """
    Stream the generated Excel file for the given job.

    Returns 404 while the job is still processing or if it failed.
    """
    settings = get_settings()
    output_path = get_output_path(settings.output_dir, job_id)

    if not output_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "Excel file not found. "
                "The job may still be processing or may have failed. "
                f"Check /status/{job_id} for current status."
            ),
        )

    logger.info("Serving download for job_id=%s", job_id)
    return FileResponse(
        path=str(output_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"invoice_items_{job_id[:8]}.xlsx",
    )
