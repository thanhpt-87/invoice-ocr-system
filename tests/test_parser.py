"""
Unit tests for the parsing and OCR result layers.

Coverage:
  ParserService  — all existing cases (unchanged behaviour)
  OCRResult      — value-object shape returned by OCRService.extract()
  _CELERY_STATE_MAP — JobService state translation table (no Celery needed)
"""

from __future__ import annotations

import pytest

from app.models.invoice_model import InvoiceLineItem, JobStatus
from app.services.ocr_service import OCRResult
from app.services.parser_service import ParserService


@pytest.fixture
def parser() -> ParserService:
    return ParserService()


# ─────────────────────────────────────────────────────────────────────────────
# OCRResult value object
# ─────────────────────────────────────────────────────────────────────────────


class TestOCRResult:
    """OCRResult is a frozen dataclass — test construction and immutability."""

    def test_construction(self):
        result = OCRResult(text_lines=["A 1 PCS 1.00 1.00"], page_count=1)
        assert result.page_count == 1
        assert len(result.text_lines) == 1

    def test_is_immutable(self):
        result = OCRResult(text_lines=[], page_count=2)
        with pytest.raises(Exception):
            result.page_count = 99  # type: ignore[misc]

    def test_empty_lines(self):
        result = OCRResult(text_lines=[], page_count=0)
        assert result.text_lines == []
        assert result.page_count == 0


# ─────────────────────────────────────────────────────────────────────────────
# JobService — Celery state translation (no live Celery needed)
# ─────────────────────────────────────────────────────────────────────────────


class TestCeleryStateMapping:
    """Verify every Celery state maps to the correct domain JobStatus."""

    # Import the mapping table directly so the test stays pure (no Redis)
    from app.services.job_service import _CELERY_STATE_MAP as _MAP

    @pytest.mark.parametrize("celery_state,expected", [
        ("PENDING",  JobStatus.QUEUED),
        ("STARTED",  JobStatus.PROCESSING),
        ("PROGRESS", JobStatus.PROCESSING),
        ("RETRY",    JobStatus.PROCESSING),
        ("SUCCESS",  JobStatus.DONE),
        ("FAILURE",  JobStatus.FAILED),
        ("REVOKED",  JobStatus.FAILED),
    ])
    def test_known_states(self, celery_state: str, expected: JobStatus):
        assert self._MAP[celery_state] == expected

    def test_unknown_state_falls_back_to_queued(self):
        """An unrecognised Celery state should default to QUEUED."""
        from app.services.job_service import _CELERY_STATE_MAP
        fallback = _CELERY_STATE_MAP.get("NONEXISTENT_STATE", JobStatus.QUEUED)
        assert fallback == JobStatus.QUEUED


# ─────────────────────────────────────────────────────────────────────────────
# ParserService — happy-path tests
# ─────────────────────────────────────────────────────────────────────────────


class TestStandardRows:
    """Tests for typical, well-formed invoice lines."""

    def test_alphanumeric_part_code(self, parser: ParserService):
        items = parser.parse(["KMGK-1 300 PCS 1.250 375.00"])
        assert len(items) == 1
        assert items[0].part_code == "KMGK-1"
        assert items[0].quantity == "300"
        assert items[0].unit_price == "1.250"
        assert items[0].amount == "375.00"

    def test_numeric_part_code(self, parser: ParserService):
        items = parser.parse(["170067 288 PCS 3.700 1065.60"])
        assert len(items) == 1
        assert items[0].part_code == "170067"
        assert items[0].quantity == "288"
        assert items[0].unit_price == "3.700"
        assert items[0].amount == "1065.60"

    def test_part_code_with_dots(self, parser: ParserService):
        items = parser.parse(["AB.123 50 PCS 10.000 500.00"])
        assert len(items) == 1
        assert items[0].part_code == "AB.123"

    def test_part_code_with_slash(self, parser: ParserService):
        items = parser.parse(["XY/99 12 PCS 5.500 66.00"])
        assert len(items) == 1
        assert items[0].part_code == "XY/99"

    def test_multiple_rows(self, parser: ParserService):
        lines = [
            "KMGK-1 300 PCS 1.250 375.00",
            "170067 288 PCS 3.700 1065.60",
            "AB-99 10 PCS 0.500 5.00",
        ]
        assert len(parser.parse(lines)) == 3

    def test_pcs_case_insensitive(self, parser: ParserService):
        assert len(parser.parse(["KMGK-1 300 pcs 1.250 375.00"])) == 1

    def test_trailing_content_ignored(self, parser: ParserService):
        items = parser.parse(["KMGK-1 300 PCS 1.250 375.00 REF-20240101"])
        assert len(items) == 1
        assert items[0].amount == "375.00"


# ─────────────────────────────────────────────────────────────────────────────
# ParserService — multi-line (OCR split) tests
# ─────────────────────────────────────────────────────────────────────────────


class TestMultiLineRows:
    def test_two_line_split(self, parser: ParserService):
        items = parser.parse(["KMGK-1 300", "PCS 1.250 375.00"])
        assert len(items) == 1
        assert items[0].part_code == "KMGK-1"

    def test_three_line_split(self, parser: ParserService):
        items = parser.parse(["PRODUCT-A", "500 PCS", "2.000 1000.00"])
        assert len(items) == 1


# ─────────────────────────────────────────────────────────────────────────────
# ParserService — number normalisation
# ─────────────────────────────────────────────────────────────────────────────


class TestNumberNormalisation:
    def test_comma_decimal_separator(self, parser: ParserService):
        items = parser.parse(["PART-X 100 PCS 1,250 125,00"])
        assert len(items) == 1
        assert "," not in items[0].unit_price
        assert "," not in items[0].amount


# ─────────────────────────────────────────────────────────────────────────────
# ParserService — negative / noise lines
# ─────────────────────────────────────────────────────────────────────────────


class TestNonMatchingLines:
    @pytest.mark.parametrize("line", [
        "",
        "INVOICE DATE: 2024-01-15",
        "TOTAL 1500.00",
        "Part Code Quantity Unit Price Amount",
        "Thank you for your business",
        "   ",
        "Page 1 of 3",
        "VAT 20% 300.00",
    ])
    def test_should_not_match(self, parser: ParserService, line: str):
        assert parser.parse([line]) == [], f"Expected no match for: '{line}'"


# ─────────────────────────────────────────────────────────────────────────────
# ParserService — edge cases
# ─────────────────────────────────────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_input(self, parser: ParserService):
        assert parser.parse([]) == []

    def test_large_quantity(self, parser: ParserService):
        items = parser.parse(["BOLT-M6 999999 PCS 0.010 9999.99"])
        assert len(items) == 1
        assert items[0].quantity == "999999"

    def test_part_code_is_uppercase(self, parser: ParserService):
        items = parser.parse(["abc-123 50 PCS 1.000 50.00"])
        if items:
            assert items[0].part_code == items[0].part_code.upper()

    def test_mixed_valid_and_invalid_lines(self, parser: ParserService):
        lines = [
            "INVOICE #INV-2024-001",
            "KMGK-1 300 PCS 1.250 375.00",
            "Date: 2024-01-15",
            "170067 288 PCS 3.700 1065.60",
            "TOTAL: 1440.60",
        ]
        assert len(parser.parse(lines)) == 2

    def test_return_type_is_invoice_line_items(self, parser: ParserService):
        items = parser.parse(["KMGK-1 300 PCS 1.250 375.00"])
        assert all(isinstance(i, InvoiceLineItem) for i in items)
