"""
Celery Worker — background OCR processing tasks.

Pipeline per task:
    PDF path
        → OCRService.extract()   → OCRResult (text_lines, page_count)
        → ParserService.parse()  → List[InvoiceLineItem]
        → ExcelService.generate() → .xlsx file

Design notes
------------
* ``sys.path`` manipulation is no longer needed.  The project root is added
  to ``PYTHONPATH`` via ``docker-compose.yml`` and ``scripts/run_dev.sh``.
* The three previously identical lazy-singleton getter functions are replaced
  by a single ``ServiceRegistry`` class using ``functools.cached_property``,
  making the pattern explicit and eliminating boilerplate repetition.
* The worker calls ``ocr.extract()`` once to obtain both text lines and page
  count, avoiding the previous double PDF-load.
"""

from __future__ import annotations

import logging
from functools import cached_property

from celery import Celery
from celery.utils.log import get_task_logger

from app.config import get_settings
from app.models.invoice_model import InvoiceData
from app.services.excel_service import ExcelService
from app.services.ocr_service import OCRService
from app.services.parser_service import ParserService
from app.utils.file_utils import get_output_path

settings = get_settings()
logger = get_task_logger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Celery application
# ──────────────────────────────────────────────────────────────────────────────

celery_app = Celery(
    "invoice_worker",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer=settings.celery_task_serializer,
    result_serializer=settings.celery_task_serializer,
    accept_content=[settings.celery_task_serializer],
    result_expires=settings.celery_result_expires,
    task_track_started=True,
    worker_prefetch_multiplier=1,  # OCR is CPU-intensive; one task at a time
    task_acks_late=True,           # Acknowledge only after the task completes
)


# ──────────────────────────────────────────────────────────────────────────────
# Service registry
# ──────────────────────────────────────────────────────────────────────────────

class _ServiceRegistry:
    """
    Holds lazily-initialised service singletons for the worker process.

    ``cached_property`` constructs each service on first access and caches
    the result on the instance — equivalent to the previous module-level
    global + getter pattern, but without the boilerplate repetition.
    """

    @cached_property
    def ocr(self) -> OCRService:
        return OCRService(
            language=settings.ocr_language,
            use_gpu=settings.ocr_use_gpu,
            dpi=settings.pdf_dpi,
        )

    @cached_property
    def parser(self) -> ParserService:
        return ParserService()

    @cached_property
    def excel(self) -> ExcelService:
        return ExcelService()


# One registry per worker process
_services = _ServiceRegistry()


# ──────────────────────────────────────────────────────────────────────────────
# Task
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(
    bind=True,
    name="workers.worker.process_invoice_task",
    max_retries=2,
    default_retry_delay=10,
)
def process_invoice_task(
    self,
    job_id: str,
    pdf_path: str,
    original_filename: str,
) -> dict:
    """
    Full OCR + parse + Excel pipeline for a single invoice PDF.

    Args:
        job_id:            UUID of the job (also names the output file).
        pdf_path:          Absolute path to the uploaded PDF.
        original_filename: Original client-provided filename (for metadata).

    Returns:
        A dict with ``job_id``, ``item_count``, ``page_count``, and
        ``output_path`` on success.

    The task retries up to ``max_retries`` times on failure.  After all
    retries are exhausted the exception is re-raised so Celery marks the
    task as FAILURE and stores the error in the result backend.
    """
    logger.info("Starting OCR job_id=%s  file=%s", job_id, original_filename)

    try:
        # ── Step 1: OCR (single PDF pass → lines + page count) ───────────────
        self.update_state(state="PROGRESS", meta={"step": "ocr"})
        ocr_result = _services.ocr.extract(pdf_path)
        logger.info(
            "job_id=%s  OCR complete: %d lines across %d page(s)",
            job_id, len(ocr_result.text_lines), ocr_result.page_count,
        )

        # ── Step 2: Parse ─────────────────────────────────────────────────────
        self.update_state(state="PROGRESS", meta={"step": "parse"})
        items = _services.parser.parse(ocr_result.text_lines)
        logger.info("job_id=%s  Parser extracted %d item(s).", job_id, len(items))

        # ── Step 3: Build domain aggregate ───────────────────────────────────
        invoice_data = InvoiceData(
            job_id=job_id,
            filename=original_filename,
            items=items,
            page_count=ocr_result.page_count,
            raw_line_count=len(ocr_result.text_lines),
        )

        # ── Step 4: Generate Excel ────────────────────────────────────────────
        self.update_state(state="PROGRESS", meta={"step": "excel"})
        output_path = get_output_path(settings.output_dir, job_id)
        _services.excel.generate(invoice_data, output_path)
        logger.info("job_id=%s  Excel written → %s", job_id, output_path.name)

        return {
            "job_id": job_id,
            "item_count": len(items),
            "output_path": str(output_path),
            "page_count": ocr_result.page_count,
        }

    except Exception as exc:
        logger.exception("job_id=%s  FAILED: %s", job_id, exc)
        try:
            raise self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            raise
