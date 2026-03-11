"""
Excel Service — generates formatted .xlsx output from extracted invoice data.

Output spec:
    - Single sheet named 'Invoice_Items'
    - Columns: Part Code | Quantity | Unit Price | Amount
    - All values are text (no formulas)
    - Professional formatting: header row, column widths, borders
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List

import openpyxl
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.utils import get_column_letter

from app.models.invoice_model import InvoiceData, InvoiceLineItem

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# Style constants
# ──────────────────────────────────────────────────────────────────────────────

_HEADER_FILL = PatternFill(
    start_color="1F4E79", end_color="1F4E79", fill_type="solid"
)
_HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
_BODY_FONT = Font(name="Calibri", size=10)
_ALTERNATE_FILL = PatternFill(
    start_color="D6E4F0", end_color="D6E4F0", fill_type="solid"
)

_THIN_SIDE = Side(border_style="thin", color="AAAAAA")
_THIN_BORDER = Border(
    left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE
)

_SHEET_NAME = "Invoice_Items"

_COLUMNS: list[tuple[str, int]] = [
    # (header label, column width in characters)
    ("Part Code", 18),
    ("Quantity", 12),
    ("Unit Price", 14),
    ("Amount", 14),
]


class ExcelService:
    """Generates a formatted Excel workbook from invoice line items."""

    def generate(
        self,
        invoice_data: InvoiceData,
        output_path: str | Path,
    ) -> Path:
        """
        Write an Excel file from an InvoiceData object.

        Args:
            invoice_data: Structured invoice data containing line items.
            output_path:  Destination path for the .xlsx file.

        Returns:
            The resolved Path of the written file.

        Raises:
            RuntimeError: If the file cannot be written.
        """
        output_path = Path(output_path)

        logger.info(
            "Generating Excel for job '%s' with %d items → %s",
            invoice_data.job_id,
            invoice_data.item_count,
            output_path.name,
        )

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = _SHEET_NAME

        self._write_header_row(sheet)
        self._write_data_rows(sheet, invoice_data.items)
        self._apply_column_widths(sheet)
        self._freeze_header(sheet)

        try:
            workbook.save(str(output_path))
        except OSError as exc:
            raise RuntimeError(
                f"Failed to write Excel file to '{output_path}': {exc}"
            ) from exc

        logger.info("Excel file written successfully: %s", output_path.name)
        return output_path

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _write_header_row(self, sheet) -> None:
        """Write and style the header row."""
        for col_index, (label, _width) in enumerate(_COLUMNS, start=1):
            cell = sheet.cell(row=1, column=col_index, value=label)
            cell.font = _HEADER_FONT
            cell.fill = _HEADER_FILL
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center")

        sheet.row_dimensions[1].height = 22

    def _write_data_rows(
        self, sheet, items: List[InvoiceLineItem]
    ) -> None:
        """Write data rows with alternating row shading."""
        for row_index, item in enumerate(items, start=2):
            values = [item.part_code, item.quantity, item.unit_price, item.amount]
            is_alternate = (row_index % 2 == 0)

            for col_index, value in enumerate(values, start=1):
                cell = sheet.cell(row=row_index, column=col_index, value=value)
                cell.font = _BODY_FONT
                cell.border = _THIN_BORDER
                cell.alignment = Alignment(
                    horizontal="right" if col_index > 1 else "left",
                    vertical="center",
                )
                if is_alternate:
                    cell.fill = _ALTERNATE_FILL

            sheet.row_dimensions[row_index].height = 18

    def _apply_column_widths(self, sheet) -> None:
        """Set column widths from the _COLUMNS specification."""
        for col_index, (_label, width) in enumerate(_COLUMNS, start=1):
            col_letter = get_column_letter(col_index)
            sheet.column_dimensions[col_letter].width = width

    @staticmethod
    def _freeze_header(sheet) -> None:
        """Freeze the header row so it stays visible when scrolling."""
        sheet.freeze_panes = "A2"
