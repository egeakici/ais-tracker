"""AIS ship type helpers."""

from __future__ import annotations


SHIP_TYPE_TEXT: dict[int, str] = {
    **{code: "Cargo" for code in range(70, 80)},
    **{code: "Tanker" for code in range(80, 90)},
}


def is_target_ship_type(ship_type: int | None) -> bool | None:
    """Return whether a ship type is in the project target range.

    Args:
        ship_type: AIS ship type code.

    Returns:
        True for cargo/tanker, False for known non-target types, None for unknown.
    """

    if ship_type is None:
        return None
    return 70 <= ship_type <= 89


def ship_type_text(ship_type: int | None) -> str | None:
    """Return a human-readable ship type label."""

    if ship_type is None:
        return None
    if 70 <= ship_type <= 79:
        return "Cargo"
    if 80 <= ship_type <= 89:
        return "Tanker"
    return f"Other ({ship_type})"
