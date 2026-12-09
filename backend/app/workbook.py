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