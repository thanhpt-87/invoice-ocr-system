"""
Pydantic data models for invoice processing.

These models are the data contract between the pipeline stages
(OCR → Parser → Excel) and the API layer.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    """Lifecycle states of an OCR processing job."""

    QUEUED = "queued"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class InvoiceLineItem(BaseModel):
    """
    A single extracted line item from an invoice table.

    All fields are stored as strings to preserve the original
    formatting (e.g. '1.250' rather than float 1.25).
    """

    part_code: str = Field(..., description="Part/product code, e.g. KMGK-1")
    quantity: str = Field(..., description="Quantity as text, e.g. '300'")
    unit_price: str = Field(..., description="Unit price as text, e.g. '1.250'")
    amount: str = Field(..., description="Line total as text, e.g. '375.00'")


class InvoiceData(BaseModel):
    """Aggregated extraction result for a single invoice."""

    job_id: str = Field(..., description="UUID of the processing job")
    filename: str = Field(..., description="Original uploaded filename")
    items: List[InvoiceLineItem] = Field(
        default_factory=list,
        description="All extracted line items",
    )
    page_count: int = Field(0, description="Number of PDF pages processed")
    raw_line_count: int = Field(0, description="Total OCR lines before filtering")

    @property
    def item_count(self) -> int:
        return len(self.items)


class UploadResponse(BaseModel):
    """Response returned immediately after a successful PDF upload."""

    job_id: str
    status: JobStatus = JobStatus.QUEUED
    message: str = "File uploaded successfully. Processing has started."


class JobStatusResponse(BaseModel):
    """Response for the /status/{job_id} endpoint."""

    job_id: str
    status: JobStatus
    error: Optional[str] = None
    item_count: Optional[int] = None
