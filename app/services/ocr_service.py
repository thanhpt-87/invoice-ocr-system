"""
OCR Service — PDF-to-text extraction pipeline.

Pipeline:
    PDF file
        → Convert each page to a high-resolution PIL Image  (pdf2image)
        → Preprocess each image                             (OpenCV)
            - Convert to greyscale
            - Denoise (fastNlMeansDenoising)
            - Adaptive threshold (binarisation)
        → Run PaddleOCR on each image                      (paddleocr)
        → Collect raw text lines

Previously the service exposed two public methods — ``extract_text_lines``
and ``get_page_count`` — each of which called ``pdf2image`` independently,
resulting in the PDF being converted to images twice.  The public API now
returns both pieces of information in a single call: ``extract()``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List

import cv2
import numpy as np
from pdf2image import convert_from_path
from paddleocr import PaddleOCR

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OCRResult:
    """Value object returned by ``OCRService.extract``."""

    text_lines: List[str]
    """All recognised text lines, in reading order across all pages."""

    page_count: int
    """Number of pages in the source PDF."""


class OCRService:
    """
    Encapsulates the full OCR pipeline for invoice PDFs.

    The PaddleOCR model is initialised once per instance and reused across
    calls to avoid the expensive model-loading overhead on every request.
    Construct a single instance in the worker process and pass it around
    (see ``workers/worker.py``).
    """

    def __init__(
        self,
        language: str = "en",
        use_gpu: bool = False,
        dpi: int = 300,
    ) -> None:
        """
        Initialise the OCR engine.

        Args:
            language: OCR language code (default ``'en'``).
            use_gpu:  Whether to use GPU acceleration.
            dpi:      Resolution for PDF→image conversion.
                      300 DPI is a safe default for printed invoices.
        """
        self._dpi = dpi
        logger.info("Initialising PaddleOCR (lang=%s, gpu=%s)", language, use_gpu)
        self._ocr = PaddleOCR(
            use_angle_cls=True,
            lang=language,
            use_gpu=use_gpu,
            show_log=False,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    def extract(self, pdf_path: str | Path) -> OCRResult:
        """
        Run the full OCR pipeline on a PDF and return text + page count.

        The PDF is converted to images exactly once.  Both the extracted
        text lines and the page count are derived from that single pass,
        eliminating redundant I/O.

        Args:
            pdf_path: Path to the PDF file.

        Returns:
            An ``OCRResult`` with ``text_lines`` and ``page_count``.

        Raises:
            FileNotFoundError: If the PDF file does not exist.
            RuntimeError:      On any OCR or image-processing failure.
        """
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        logger.info("Starting OCR pipeline for: %s", pdf_path.name)

        pages = self._pdf_to_images(pdf_path)
        page_count = len(pages)
        logger.info("Converted %d PDF page(s) to images.", page_count)

        all_lines: List[str] = []
        for page_index, pil_image in enumerate(pages, start=1):
            logger.debug("Processing page %d / %d", page_index, page_count)
            preprocessed = self._preprocess_image(pil_image)
            page_lines = self._run_ocr(preprocessed)
            logger.debug("Page %d: extracted %d text line(s).", page_index, len(page_lines))
            all_lines.extend(page_lines)

        logger.info("OCR complete — %d lines across %d page(s).", len(all_lines), page_count)
        return OCRResult(text_lines=all_lines, page_count=page_count)

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _pdf_to_images(self, pdf_path: Path) -> list:
        """
        Convert every PDF page to a PIL Image at the configured DPI.

        Args:
            pdf_path: Validated path to the PDF.

        Returns:
            List of PIL Image objects, one per page.

        Raises:
            RuntimeError: If pdf2image fails to convert the file.
        """
        try:
            return convert_from_path(str(pdf_path), dpi=self._dpi)
        except Exception as exc:
            raise RuntimeError(
                f"pdf2image failed to convert '{pdf_path.name}': {exc}"
            ) from exc

    def _preprocess_image(self, pil_image) -> np.ndarray:
        """
        Apply OpenCV preprocessing to improve OCR accuracy.

        Steps:
            1. Convert PIL (RGB) → NumPy (BGR)
            2. Greyscale conversion
            3. Gaussian denoise
            4. Adaptive threshold (binarisation)

        Args:
            pil_image: A PIL Image from pdf2image.

        Returns:
            Preprocessed single-channel 8-bit NumPy array.
        """
        img_array = np.array(pil_image)
        bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
        grey = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        denoised = cv2.fastNlMeansDenoising(grey, h=10)
        binary = cv2.adaptiveThreshold(
            denoised,
            maxValue=255,
            adaptiveMethod=cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            thresholdType=cv2.THRESH_BINARY,
            blockSize=11,
            C=2,
        )
        return binary

    def _run_ocr(self, image: np.ndarray) -> List[str]:
        """
        Run PaddleOCR on a preprocessed image and return text lines.

        Args:
            image: Single-channel (binary) NumPy array.

        Returns:
            Ordered list of recognised text strings.
        """
        results = self._ocr.ocr(image, cls=True)

        lines: List[str] = []
        if not results or results[0] is None:
            return lines

        for line in results[0]:
            # PaddleOCR result format: [[bbox_points], (text, confidence)]
            if line and len(line) >= 2:
                text, confidence = line[1]
                if text and text.strip():
                    lines.append(text.strip())
                    logger.debug("OCR line (conf=%.2f): %s", confidence, text.strip())

        return lines
