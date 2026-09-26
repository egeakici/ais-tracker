"""Normalize AISStream messages into project dictionaries."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from config.mid_country_map import country_for_mmsi
from config.ship_type_codes import is_target_ship_type


def _first_present(*values: Any) -> Any:
    """Return the first value that is not None or empty string."""

    for value in values:
        if value not in (None, ""):
            return value
    return None


def _as_int(value: Any, *, zero_is_none: bool = False) -> int | None:
    if value in (None, ""):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    if zero_is_none and parsed == 0:
        return None
    return parsed


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clean_sog(value: Any) -> float | None:
    """Return AIS speed over ground, excluding protocol sentinel values."""

    parsed = _as_float(value)
    if parsed is None or parsed < 0 or parsed >= 102.3:
        return None
    return parsed


def _clean_cog(value: Any) -> float | None:
    """Return course over ground in degrees, excluding the 360 sentinel."""

    parsed = _as_float(value)
    if parsed is None or parsed < 0 or parsed >= 360:
        return None
    return parsed


def _clean_heading(value: Any) -> int | None:
    """Return true heading in degrees, excluding the 511 sentinel."""

    parsed = _as_int(value)
    if parsed is None or parsed < 0 or parsed >= 360:
        return None
    return parsed


def _clean_text(value: Any) -> str | None:
    """Normalize AIS free-text fields while preserving unknowns as None."""

    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_recorded_at(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC)
    text = str(value).strip().replace(" UTC", "")
    iso_text = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso_text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S.%f %z",
        "%Y-%m-%d %H:%M:%S %z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            parsed = datetime.strptime(text, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC)
        except ValueError:
            continue
    return None


def _position_report_payload(msg: dict[str, Any]) -> dict[str, Any]:
    """Return the nested PositionReport payload, tolerating minor shape variants."""

    body = msg.get("Message") or {}
    if not isinstance(body, dict):
        return {}
    report = body.get("PositionReport") or body.get("PositionReportClassA") or {}
    return report if isinstance(report, dict) else {}


def _parse_eta(eta: dict[str, Any] | None, now: datetime | None = None) -> datetime | None:
    if not eta:
        return None
    now = now or datetime.now(UTC)
    month = _as_int(eta.get("Month"))
    day = _as_int(eta.get("Day"))
    hour = _as_int(eta.get("Hour"))
    minute = _as_int(eta.get("Minute"))
    if None in (month, day, hour, minute):
        return None
    try:
        parsed = datetime(now.year, month, day, hour, minute, tzinfo=UTC)
    except ValueError:
        return None
    if parsed < now:
        try:
            parsed = parsed.replace(year=now.year + 1)
        except ValueError:
            return None
    return parsed


def parse_position_report(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Parse an AISStream PositionReport message.

    Returns:
        Normalized dict with mmsi, recorded_at, lat, lon, sog, cog, heading, rot,
        nav_status and optional ship_name; None when required fields are invalid.
    """

    if msg.get("MessageType") != "PositionReport":
        return None
    metadata = msg.get("MetaData") or {}
    report = _position_report_payload(msg)
    mmsi = _as_int(_first_present(report.get("UserID"), metadata.get("MMSI"), metadata.get("MMSI_String")))
    lat = _as_float(
        _first_present(
            report.get("Latitude"),
            report.get("latitude"),
            metadata.get("latitude"),
            metadata.get("Latitude"),
        )
    )
    lon = _as_float(
        _first_present(
            report.get("Longitude"),
            report.get("longitude"),
            metadata.get("longitude"),
            metadata.get("Longitude"),
        )
    )
    recorded_at = _parse_recorded_at(
        _first_present(metadata.get("time_utc"), metadata.get("TimeUTC"), metadata.get("time"))
    )
    if mmsi is None or lat is None or lon is None or recorded_at is None:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return {
        "mmsi": mmsi,
        "recorded_at": recorded_at,
        "lat": lat,
        "lon": lon,
        "sog": _clean_sog(report.get("Sog")),
        "cog": _clean_cog(report.get("Cog")),
        "heading": _clean_heading(report.get("TrueHeading")),
        "rot": _as_float(report.get("RateOfTurn")),
        "nav_status": _as_int(report.get("NavigationalStatus")),
        "ship_name": _clean_text(metadata.get("ShipName")),
    }


def parse_ship_static_data(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Parse an AISStream ShipStaticData message.

    Non-target ship types are returned with is_target_type=False so downstream
    filtering can be retroactive without deleting historical raw observations.
    """

    if msg.get("MessageType") != "ShipStaticData":
        return None
    metadata = msg.get("MetaData") or {}
    data = (msg.get("Message") or {}).get("ShipStaticData") or {}
    mmsi = _as_int(data.get("UserID") or metadata.get("MMSI"))
    ship_type = _as_int(data.get("Type"))
    if mmsi is None:
        return None
    dimension = data.get("Dimension") or {}
    length_parts = [_as_int(dimension.get("A")), _as_int(dimension.get("B"))]
    width_parts = [_as_int(dimension.get("C")), _as_int(dimension.get("D"))]
    length_m = sum(part for part in length_parts if part is not None) or None
    width_m = sum(part for part in width_parts if part is not None) or None
    return {
        "mmsi": mmsi,
        "name": _clean_text(data.get("Name") or metadata.get("ShipName")),
        "callsign": _clean_text(data.get("CallSign")),
        "imo": _as_int(data.get("ImoNumber"), zero_is_none=True),
        "ship_type": ship_type,
        "is_target_type": is_target_ship_type(ship_type),
        "length_m": length_m,
        "width_m": width_m,
        "destination": _clean_text(data.get("Destination")),
        "eta": _parse_eta(data.get("Eta")),
        "draft": _as_float(data.get("MaximumStaticDraught")),
        "flag_country": country_for_mmsi(mmsi),
    }
