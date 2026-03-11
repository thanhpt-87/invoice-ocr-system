"""
Parser Service — Regex-based invoice line item extraction.

Transforms raw OCR text lines into structured InvoiceLineItem objects.

Supported row patterns:
    KMGK-1 300 PCS 1.250 375.00
    170067 288 PCS 3.700 1065.60
    AB-123-X 1000 PCS 0.500 500.00

The parser applies several strategies in order:
    1. Primary single-line pattern   (standard invoice row on one line)
    2. Compound pattern              (with optional alphanumeric suffix)
    3. Multi-token assembly          (handles OCR-split lines by joining
                                      consecutive lines before matching)
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional

from app.models.invoice_model import InvoiceLineItem

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# Regex patterns
# ──────────────────────────────────────────────────────────────────────────────

# Primary pattern — handles the most common single-line invoice row:
#   PART_CODE  QUANTITY PCS  UNIT_PRICE  AMOUNT  [optional_suffix]
#
# Groups:  1=part_code  2=quantity  3=unit_price  4=amount
_PATTERN_PRIMARY = re.compile(
    r"""
    ^                               # start of string
    ([A-Z0-9][A-Z0-9\-\.\/]*)      # group 1: part code  (e.g. KMGK-1, 170067)
    \s+
    (\d{1,6})                       # group 2: quantity   (up to 6 digits)
    \s+
    PCS                             # literal "PCS"
    \s+
    (\d{1,8}(?:[.,]\d{1,4}))        # group 3: unit price (e.g. 1.250, 3,700)
    \s+
    (\d{1,10}(?:[.,]\d{1,4}))       # group 4: amount     (e.g. 375.00, 1065.60)
    .*                              # optional trailing content (ref numbers etc.)
    $
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Looser fallback pattern — tolerates OCR artefacts like missing spaces
_PATTERN_LOOSE = re.compile(
    r"([A-Z0-9][A-Z0-9\-\.\/]{1,20})\s+(\d{1,6})\s*PCS\s+(\d[\d.,]+)\s+(\d[\d.,]+)",
    re.IGNORECASE,
)


class ParserService:
    """
    Extracts structured invoice line items from raw OCR text.

    Usage::

        parser = ParserService()
        items = parser.parse(ocr_lines)
    """

    # Maximum number of consecutive lines to join when looking for
    # split rows caused by OCR line-wrapping
    _MAX_JOIN_WINDOW: int = 3

    def parse(self, ocr_lines: List[str]) -> List[InvoiceLineItem]:
        """
        Parse OCR text lines and extract invoice items.

        The method tries three strategies in order:
          1. Match each line individually with the primary pattern.
          2. Match each line with the looser fallback pattern.
          3. Join adjacent lines (sliding window) and retry matching.

        Args:
            ocr_lines: Raw text lines produced by the OCR engine.

        Returns:
            De-duplicated list of InvoiceLineItem objects.
        """
        items: List[InvoiceLineItem] = []
        matched_indices: set[int] = set()

        # ── Strategy 1 & 2: single-line matching ──────────────────────────────
        for idx, line in enumerate(ocr_lines):
            normalised = self._normalise_line(line)
            item = self._match_line(normalised)
            if item:
                items.append(item)
                matched_indices.add(idx)
                logger.debug("Matched (single-line) index=%d: %s", idx, line)

        # ── Strategy 3: multi-line window matching ─────────────────────────────
        for start in range(len(ocr_lines)):
            if start in matched_indices:
                continue
            for window in range(2, self._MAX_JOIN_WINDOW + 1):
                end = start + window
                if end > len(ocr_lines):
                    break
                if any(i in matched_indices for i in range(start, end)):
                    continue
                combined = " ".join(
                    self._normalise_line(ocr_lines[i])
                    for i in range(start, end)
                )
                item = self._match_line(combined)
                if item:
                    items.append(item)
                    matched_indices.update(range(start, end))
                    logger.debug(
                        "Matched (multi-line window=%d) start=%d: %s",
                        window, start, combined,
                    )
                    break

        logger.info(
            "Parser: %d candidate lines → %d items extracted.",
            len(ocr_lines),
            len(items),
        )
        return items

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _match_line(self, line: str) -> Optional[InvoiceLineItem]:
        """
        Attempt to match a (possibly combined) text line.

        Tries the primary pattern first, then the loose fallback.

        Args:
            line: Normalised text to match.

        Returns:
            An InvoiceLineItem on success, or None.
        """
        for pattern in (_PATTERN_PRIMARY, _PATTERN_LOOSE):
            match = pattern.match(line)
            if match:
                part_code, quantity, unit_price, amount = match.groups()[:4]
                return InvoiceLineItem(
                    part_code=part_code.upper(),
                    quantity=quantity,
                    unit_price=self._normalise_number(unit_price),
                    amount=self._normalise_number(amount),
                )
        return None

    @staticmethod
    def _normalise_line(line: str) -> str:
        """
        Normalise OCR artefacts in a text line.

        - Collapse whitespace
        - Uppercase
        - Replace common OCR confusables (O↔0, l↔1 in numeric context)
        """
        # Collapse multiple whitespace to single space
        normalised = re.sub(r"\s+", " ", line.strip())
        # Uppercase for consistent matching
        normalised = normalised.upper()
        # Common OCR substitutions in numeric regions
        # e.g. 'l' recognised as '1' in digit sequences
        normalised = re.sub(r"(?<=\d)O(?=\d)", "0", normalised)
        return normalised

    @staticmethod
    def _normalise_number(value: str) -> str:
        """
        Normalise a numeric string to use '.' as decimal separator.

        Some locales / OCR engines output ',' instead of '.'.

        Args:
            value: Raw numeric string, e.g. '1,250' or '1.250'.

        Returns:
            Normalised string, e.g. '1.250'.
        """
        # If comma appears to be a decimal separator (only one, near the end)
        comma_count = value.count(",")
        dot_count = value.count(".")
        if comma_count == 1 and dot_count == 0:
            # Treat single comma as decimal separator
            return value.replace(",", ".")
        # Otherwise strip any thousands-separator commas
        return value.replace(",", "")
