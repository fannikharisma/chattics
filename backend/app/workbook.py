"""The Semantic Layer workbook contract.

Build guide 11, Step 1. Export and import both read this one definition, so
sheet names, header text and header order cannot drift apart.

Header text is the contract. Do not rename it without a migration path.
"""

from dataclasses import dataclass

HEADER_ROW = 1
JOIN_SEPARATOR = ","


@dataclass(frozen=True, slots=True)
class SheetSpec:
    """One sheet: its name and its headers, in order."""

    name: str
    columns: tuple[str, ...]


SHEETS: tuple[SheetSpec, ...] = (
    SheetSpec("Tables", ("Table", "Meaning", "Grain")),
    SheetSpec(
        "Relationships",
        ("From Table", "From Columns", "To Table", "To Columns"),
    ),
    SheetSpec("Columns", ("Table", "Column", "Meaning")),
    SheetSpec(
        "KPIs",
        (
            "Name",
            "Also called",
            "Description",
            "Compare at",
            "Time column",
            "Formula",
            "Default period (days)",
            "Unit",
        ),
    ),
    SheetSpec("KPI inputs", ("KPI", "Input label", "Source type", "Source")),
    SheetSpec("KPI rules", ("KPI", "Rule")),
)

SHEET_NAMES: tuple[str, ...] = tuple(sheet.name for sheet in SHEETS)
SHEET_BY_NAME: dict[str, SheetSpec] = {sheet.name: sheet for sheet in SHEETS}

# Sheet widths are presentation only. They do not change the header contract.
COLUMN_WIDTHS: dict[str, tuple[int, ...]] = {
    "Tables": (28, 60, 28),
    "Relationships": (28, 36, 28, 36),
    "Columns": (28, 28, 60),
    "KPIs": (24, 24, 60, 14, 20, 60, 22, 12),
    "KPI inputs": (24, 28, 14, 48),
    "KPI rules": (24, 70),
}


def build_workbook(rows: dict[str, list[tuple[object, ...]]]) -> bytes:
    """Build the six-sheet workbook in memory, in contract order.

    ``rows`` is keyed by sheet name. A missing key gives an empty sheet with
    its header row. openpyxl is imported here so app startup does not load it.
    """
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    workbook = Workbook(write_only=True)
    header_font = Font(bold=True)

    for sheet in SHEETS:
        worksheet = workbook.create_sheet(title=sheet.name)
        worksheet.freeze_panes = "A2"

        for index, width in enumerate(
            COLUMN_WIDTHS.get(sheet.name, ()), start=1
        ):
            worksheet.column_dimensions[
                get_column_letter(index)
            ].width = width

        header = []
        for title in sheet.columns:
            cell = WriteOnlyCell(worksheet, value=title)
            cell.font = header_font
            header.append(cell)
        worksheet.append(header)

        for row in rows.get(sheet.name, ()):
            worksheet.append(row)

    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()