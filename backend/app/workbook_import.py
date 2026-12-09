"""Parse and validate a Semantic Layer workbook before anything is written.

Build guide 11, Step 3. This module never touches the database. It receives
the Tenant's current names, reads the uploaded workbook, and returns either
fully parsed rows or every issue found.
"""

from dataclasses import dataclass
from difflib import get_close_matches
from io import BytesIO
from typing import Any

from app.kpis import GRAIN_LABELS, canonical_grain, grain_is_finer
from app.workbook import SHEET_NAMES


class WorkbookUnreadable(Exception):
    """The uploaded bytes are not a readable .xlsx file."""


@dataclass(frozen=True, slots=True)
class WorkbookIssue:
    sheet: str
    row: int
    message: str
    suggestion: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "sheet": self.sheet,
            "row": self.row,
            "message": self.message,
            "suggestion": self.suggestion,
        }


@dataclass(frozen=True, slots=True)
class WorkbookTable:
    name: str
    meaning: str
    grain: str


@dataclass(frozen=True, slots=True)
class WorkbookColumn:
    table: str
    column: str
    meaning: str


@dataclass(frozen=True, slots=True)
class WorkbookRelationship:
    from_table: str
    from_columns: tuple[str, ...]
    to_table: str
    to_columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkbookKpiInput:
    label: str
    source_type: str
    source: str


@dataclass(frozen=True, slots=True)
class WorkbookKpi:
    name: str
    also_called: str | None
    description: str | None
    grain: str
    time_column: str
    formula: str
    default_period_days: int | None
    unit: str | None
    inputs: tuple[WorkbookKpiInput, ...]
    rules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkbookImport:
    tables: tuple[WorkbookTable, ...] = ()
    columns: tuple[WorkbookColumn, ...] = ()
    relationships: tuple[WorkbookRelationship, ...] = ()
    kpis: tuple[WorkbookKpi, ...] = ()
    issues: tuple[WorkbookIssue, ...] = ()
    has_relationships_sheet: bool = False


@dataclass(frozen=True, slots=True)
class _KpiRow:
    row: int
    name: str
    key: str
    also_called: str | None
    description: str | None
    grain: str
    time_column: str
    formula: str
    default_period_days: int | None
    unit: str | None


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _days(value: object) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    try:
        number = float(str(value).strip())
    except ValueError:
        return None
    return int(number) if number.is_integer() else None


def _suggest(value: str, choices: dict[str, str]) -> str | None:
    match = get_close_matches(value, choices.keys(), n=1, cutoff=0.6)
    return f'Did you mean "{choices[match[0]]}"?' if match else None


def _rows(
    workbook: Any, sheet_name: str
) -> list[tuple[int, dict[str, object]]]:
    if sheet_name not in workbook.sheetnames:
        return []
    values = workbook[sheet_name].iter_rows(values_only=True)
    header = next(values, ())
    positions = {
        _text(title): index
        for index, title in enumerate(header)
        if _text(title)
    }
    rows: list[tuple[int, dict[str, object]]] = []
    for row_number, cells in enumerate(values, start=2):
        if all(not _text(cell) for cell in cells):
            continue
        rows.append(
            (
                row_number,
                {
                    name: cells[index] if index < len(cells) else None
                    for name, index in positions.items()
                },
            )
        )
    return rows


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(","))


def parse_workbook(
    data: bytes,
    *,
    table_columns: dict[str, set[str]],
    kpi_names: dict[str, str],
    kpi_grains: dict[str, str],
    kpi_edges: dict[str, tuple[str, ...]],
    maximum_period_days: int,
) -> WorkbookImport:
    """Read every sheet and collect all issues. Pure: no database writes."""
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(
            BytesIO(data), read_only=True, data_only=True
        )
    except Exception as exc:
        raise WorkbookUnreadable from exc

    issues: list[WorkbookIssue] = []

    def add(
        sheet: str,
        row: int,
        message: str,
        suggestion: str | None = None,
    ) -> None:
        issues.append(WorkbookIssue(sheet, row, message, suggestion))

    table_names = {name: name for name in table_columns}
    present_sheets = frozenset(
        name for name in workbook.sheetnames if name in SHEET_NAMES
    )

    tables: list[WorkbookTable] = []
    columns: list[WorkbookColumn] = []
    relationships: list[WorkbookRelationship] = []
    kpi_rows: list[_KpiRow] = []
    known_keys = dict(kpi_names)

    for row, cells in _rows(workbook, "Tables"):
        name = _text(cells.get("Table"))
        meaning = _text(cells.get("Meaning"))
        grain = _text(cells.get("Grain"))
        if not name:
            add("Tables", row, "Missing Table")
            continue
        if name not in table_columns:
            add(
                "Tables",
                row,
                f'Unknown table "{name}"',
                _suggest(name, table_names),
            )
            continue
        tables.append(WorkbookTable(name, meaning, grain))

    for row, cells in _rows(workbook, "Columns"):
        table = _text(cells.get("Table"))
        column = _text(cells.get("Column"))
        meaning = _text(cells.get("Meaning"))
        if not table:
            add("Columns", row, "Missing Table")
            continue
        if not column:
            add("Columns", row, "Missing Column")
            continue
        if table not in table_columns:
            add(
                "Columns",
                row,
                f'Unknown table "{table}"',
                _suggest(table, table_names),
            )
            continue
        if column not in table_columns[table]:
            add(
                "Columns",
                row,
                f'Unknown column "{column}" on table "{table}"',
                _suggest(
                    column, {name: name for name in table_columns[table]}
                ),
            )
            continue
        columns.append(WorkbookColumn(table, column, meaning))

    for row, cells in _rows(workbook, "Relationships"):
        from_table = _text(cells.get("From Table"))
        from_raw = _text(cells.get("From Columns"))
        to_table = _text(cells.get("To Table"))
        to_raw = _text(cells.get("To Columns"))

        missing = [
            (header, value)
            for header, value in (
                ("From Table", from_table),
                ("From Columns", from_raw),
                ("To Table", to_table),
                ("To Columns", to_raw),
            )
            if not value
        ]
        if missing:
            for header, _ in missing:
                add("Relationships", row, f"Missing {header}")
            continue

        from_columns = _split(from_raw)
        to_columns = _split(to_raw)
        valid = True

        if not all(from_columns) or not all(to_columns):
            add(
                "Relationships",
                row,
                "Add at least one column on each side of the join.",
            )
            valid = False

        if from_table not in table_columns:
            add(
                "Relationships",
                row,
                f'Unknown table "{from_table}"',
                _suggest(from_table, table_names),
            )
            valid = False
        else:
            for column in from_columns:
                if column and column not in table_columns[from_table]:
                    add(
                        "Relationships",
                        row,
                        f'Unknown column "{column}" on table "{from_table}"',
                        _suggest(
                            column,
                            {name: name for name in table_columns[from_table]},
                        ),
                    )
                    valid = False

        if to_table not in table_columns:
            add(
                "Relationships",
                row,
                f'Unknown table "{to_table}"',
                _suggest(to_table, table_names),
            )
            valid = False
        else:
            for column in to_columns:
                if column and column not in table_columns[to_table]:
                    add(
                        "Relationships",
                        row,
                        f'Unknown column "{column}" on table "{to_table}"',
                        _suggest(
                            column,
                            {name: name for name in table_columns[to_table]},
                        ),
                    )
                    valid = False

        if len(from_columns) != len(to_columns):
            add(
                "Relationships",
                row,
                "Use the same number of columns on both sides of the join.",
            )
            valid = False

        if valid:
            relationships.append(
                WorkbookRelationship(
                    from_table, from_columns, to_table, to_columns
                )
            )

    for row, cells in _rows(workbook, "KPIs"):
        name = _text(cells.get("Name"))
        compare = _text(cells.get("Compare at"))
        time_column = _text(cells.get("Time column"))
        formula = _text(cells.get("Formula"))

        for header, value in (
            ("Name", name),
            ("Compare at", compare),
            ("Time column", time_column),
            ("Formula", formula),
        ):
            if not value:
                add("KPIs", row, f"Missing {header}")

        if not name:
            continue

        key = name.casefold()
        known_keys[key] = name

        grain = canonical_grain(compare) if compare else None
        if compare and grain is None:
            add(
                "KPIs",
                row,
                "Compare at must be Day, Week, Month, Quarter or Year.",
                "Choose one of those labels.",
            )

        raw_period = cells.get("Default period (days)")
        period_raw = _text(raw_period)
        period = _days(raw_period) if period_raw else None
        if period_raw and period is None:
            add(
                "KPIs",
                row,
                "Default period (days) must be a whole number.",
            )
        if period is not None and period < 1:
            add("KPIs", row, "Default period (days) must be at least 1.")
        if period is not None and period > maximum_period_days:
            add(
                "KPIs",
                row,
                f"Default period (days) must be at most "
                f"{maximum_period_days}.",
                f"Use {maximum_period_days} or fewer.",
            )

        if grain is None:
            continue

        kpi_rows.append(
            _KpiRow(
                row=row,
                name=name,
                key=key,
                also_called=_text(cells.get("Also called")) or None,
                description=_text(cells.get("Description")) or None,
                grain=grain,
                time_column=time_column,
                formula=formula,
                default_period_days=period,
                unit=_text(cells.get("Unit")) or None,
            )
        )

    groups: dict[str, list[_KpiRow]] = {}
    for kpi in kpi_rows:
        groups.setdefault(kpi.key, []).append(kpi)
    for group in groups.values():
        if len(group) > 1:
            for kpi in group:
                add(
                    "KPIs",
                    kpi.row,
                    f'Duplicate KPI name "{kpi.name}".',
                    "Use a different name for each KPI.",
                )

    inputs_by_key: dict[str, list[WorkbookKpiInput]] = {}
    rules_by_key: dict[str, list[str]] = {}
    edges = {key: set(value) for key, value in kpi_edges.items()}
    kpi_choices = dict(known_keys)

    for row, cells in _rows(workbook, "KPI inputs"):
        kpi_name = _text(cells.get("KPI"))
        label = _text(cells.get("Input label"))
        source_type = _text(cells.get("Source type")).lower()
        source = _text(cells.get("Source"))

        missing = [
            (header, value)
            for header, value in (
                ("KPI", kpi_name),
                ("Input label", label),
                ("Source type", source_type),
                ("Source", source),
            )
            if not value
        ]
        if missing:
            for header, _ in missing:
                add("KPI inputs", row, f"Missing {header}")
            continue

        key = kpi_name.casefold()
        if key not in known_keys:
            add(
                "KPI inputs",
                row,
                f'Unknown KPI "{kpi_name}"',
                _suggest(key, kpi_choices),
            )
            continue

        if source_type not in ("column", "kpi"):
            add(
                "KPI inputs",
                row,
                'Source type must be "column" or "kpi".',
            )
            continue

        valid = True
        if source_type == "column":
            table_name, separator, column_name = source.rpartition(".")
            if not separator or not table_name or not column_name:
                add(
                    "KPI inputs",
                    row,
                    "Source must be a table-qualified column, for example "
                    '"fact_monthly_po.month".',
                )
                valid = False
            elif table_name not in table_columns:
                add(
                    "KPI inputs",
                    row,
                    f'Unknown table "{table_name}"',
                    _suggest(table_name, table_names),
                )
                valid = False
            elif column_name not in table_columns[table_name]:
                add(
                    "KPI inputs",
                    row,
                    f'Unknown column "{column_name}" on table '
                    f'"{table_name}"',
                    _suggest(
                        column_name,
                        {
                            name: name
                            for name in table_columns[table_name]
                        },
                    ),
                )
                valid = False
        else:
            if source.casefold() not in known_keys:
                add(
                    "KPI inputs",
                    row,
                    f'Unknown KPI "{source}"',
                    _suggest(source.casefold(), kpi_choices),
                )
                valid = False

        if valid:
            inputs_by_key.setdefault(key, []).append(
                WorkbookKpiInput(label, source_type, source)
            )
            if source_type == "kpi":
                edges.setdefault(key, set()).add(source.casefold())

    for row, cells in _rows(workbook, "KPI rules"):
        kpi_name = _text(cells.get("KPI"))
        rule = _text(cells.get("Rule"))
        if not kpi_name:
            add("KPI rules", row, "Missing KPI")
            continue

        key = kpi_name.casefold()
        if key not in known_keys:
            add(
                "KPI rules",
                row,
                f'Unknown KPI "{kpi_name}"',
                _suggest(key, kpi_choices),
            )
            continue

        if not rule:
            add("KPI rules", row, "Missing Rule")
            continue
        rules_by_key.setdefault(key, []).append(rule)

    for kpi in kpi_rows:
        if not inputs_by_key.get(kpi.key):
            add(
                "KPIs",
                kpi.row,
                "Missing inputs",
                "Add at least one row to the KPI inputs sheet.",
            )

    grain_by_key = dict(kpi_grains)
    for kpi in kpi_rows:
        grain_by_key[kpi.key] = kpi.grain

    for kpi in kpi_rows:
        for item in inputs_by_key.get(kpi.key, ()):
            if item.source_type != "kpi":
                continue
            source_grain = grain_by_key.get(item.source.casefold())
            if source_grain and grain_is_finer(kpi.grain, source_grain):
                label = GRAIN_LABELS.get(source_grain, source_grain)
                add(
                    "KPIs",
                    kpi.row,
                    f'This KPI cannot be finer than "{item.source}" '
                    f"({label}).",
                    f"Choose {label} or coarser.",
                )

    def reaches(start: str) -> bool:
        stack = list(edges.get(start, ()))
        seen: set[str] = set()
        while stack:
            node = stack.pop()
            if node == start:
                return True
            if node in seen:
                continue
            seen.add(node)
            stack.extend(edges.get(node, ()))
        return False

    for kpi in kpi_rows:
        if reaches(kpi.key):
            add(
                "KPIs",
                kpi.row,
                "Circular reference: this KPI uses itself through other "
                "KPIs.",
                "Remove one of the inputs that closes the circle.",
            )

    kpis = [
        WorkbookKpi(
            name=kpi.name,
            also_called=kpi.also_called,
            description=kpi.description,
            grain=kpi.grain,
            time_column=kpi.time_column,
            formula=kpi.formula,
            default_period_days=kpi.default_period_days,
            unit=kpi.unit,
            inputs=tuple(inputs_by_key.get(kpi.key, ())),
            rules=tuple(rules_by_key.get(kpi.key, ())),
        )
        for kpi in kpi_rows
    ]

    workbook.close()
    return WorkbookImport(
        tables=tuple(tables),
        columns=tuple(columns),
        relationships=tuple(relationships),
        kpis=tuple(kpis),
        issues=tuple(issues),
        has_relationships_sheet="Relationships" in present_sheets,
    )