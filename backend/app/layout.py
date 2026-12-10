"""Deterministic Dashboard layout rules: the AI's fallback and its validator.

Pure functions only. A layout is an ordered list of ``(item_id, width)``; every
item appears once. Widths map to the 12-column grid (3, 4, 6 or 12 columns).
"""

from collections.abc import Sequence
from uuid import UUID

WIDTHS = ("quarter", "third", "half", "full")

Layout = list[tuple[UUID, str]]


def _single_widths(count: int) -> list[str]:
    if count >= 4:
        return ["quarter"] * count
    return {3: ["third"] * 3, 2: ["half"] * 2, 1: ["third"]}.get(count, [])


def _pair_widths(count: int) -> list[str]:
    widths = ["half"] * (count // 2 * 2)
    return widths + (["full"] if count % 2 else [])


def fallback_layout(items: Sequence[tuple[UUID, str]]) -> Layout:
    """Single numbers, then lines, then bars and pies, in balanced rows."""
    singles = [item_id for item_id, kind in items if kind == "single_number"]
    lines = [item_id for item_id, kind in items if kind == "line"]
    others = [
        item_id for item_id, kind in items if kind not in ("single_number", "line")
    ]
    ordered = singles + lines + others
    widths = (
        _single_widths(len(singles))
        + ["full"] * len(lines)
        + _pair_widths(len(others))
    )
    return list(zip(ordered, widths, strict=True))


def valid_layout(
    proposal: Sequence[tuple[UUID, str]], items: Sequence[tuple[UUID, str]]
) -> bool:
    """A proposal is valid when it covers every item once with a known width."""
    expected = {item_id for item_id, _ in items}
    proposed = [item_id for item_id, _ in proposal]
    return (
        len(proposed) == len(items)
        and set(proposed) == expected
        and all(width in WIDTHS for _, width in proposal)
    )
