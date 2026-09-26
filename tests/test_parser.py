from datetime import UTC, datetime

from src.ingestion.parser import parse_position_report, parse_ship_static_data


def test_parse_position_report() -> None:
    message = {
        "MessageType": "PositionReport",
        "MetaData": {
            "MMSI": 271001234,
            "ShipName": "SAMPLE HORIZON",
            "time_utc": "2026-06-30 14:23:11 +0000 UTC",
        },
        "Message": {
            "PositionReport": {
                "UserID": 271001234,
                "Latitude": 41.0182,
                "Longitude": 29.0234,
                "Sog": 12.5,
                "Cog": 87.3,
                "TrueHeading": 88,
                "RateOfTurn": 0,
                "NavigationalStatus": 0,
            }
        },
    }

    parsed = parse_position_report(message)

    assert parsed is not None
    assert parsed["mmsi"] == 271001234
    assert parsed["lat"] == 41.0182
    assert parsed["lon"] == 29.0234
    assert parsed["recorded_at"] == datetime(2026, 6, 30, 14, 23, 11, tzinfo=UTC)
    assert parsed["nav_status"] == 0


def test_parse_position_report_with_fractional_time() -> None:
    message = {
        "MessageType": "PositionReport",
        "MetaData": {
            "MMSI_String": "271001234",
            "ShipName": "SAMPLE HORIZON",
            "latitude": 41.0182,
            "longitude": 29.0234,
            "time_utc": "2026-06-30 14:23:11.123456 +0000 UTC",
        },
        "Message": {
            "PositionReport": {
                "Sog": 12.5,
                "Cog": 87.3,
                "TrueHeading": 88,
                "RateOfTurn": 0,
                "NavigationalStatus": 0,
            }
        },
    }

    parsed = parse_position_report(message)

    assert parsed is not None
    assert parsed["mmsi"] == 271001234
    assert parsed["recorded_at"] == datetime(2026, 6, 30, 14, 23, 11, 123456, tzinfo=UTC)


def test_parse_position_report_rejects_invalid_coordinates() -> None:
    message = {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 271001234, "time_utc": "2026-06-30 14:23:11 +0000 UTC"},
        "Message": {"PositionReport": {"Latitude": 141.0, "Longitude": 29.0}},
    }

    assert parse_position_report(message) is None


def test_parse_position_report_cleans_ais_sentinels() -> None:
    message = {
        "MessageType": "PositionReport",
        "MetaData": {
            "MMSI": 271001234,
            "ShipName": "  SAMPLE HORIZON  ",
            "time_utc": "2026-06-30 14:23:11 +0000 UTC",
        },
        "Message": {
            "PositionReport": {
                "UserID": 271001234,
                "Latitude": 41.0182,
                "Longitude": 29.0234,
                "Sog": 102.3,
                "Cog": 360,
                "TrueHeading": 511,
                "NavigationalStatus": 15,
            }
        },
    }

    parsed = parse_position_report(message)

    assert parsed is not None
    assert parsed["sog"] is None
    assert parsed["cog"] is None
    assert parsed["heading"] is None
    assert parsed["ship_name"] == "SAMPLE HORIZON"


def test_parse_ship_static_data_target_type() -> None:
    message = {
        "MessageType": "ShipStaticData",
        "MetaData": {"MMSI": 271001234},
        "Message": {
            "ShipStaticData": {
                "UserID": 271001234,
                "Name": "  SAMPLE HORIZON  ",
                "CallSign": " OXKJ2 ",
                "ImoNumber": 9778733,
                "Type": 71,
                "Destination": " TRMER ",
                "Eta": {"Month": 7, "Day": 5, "Hour": 14, "Minute": 0},
                "MaximumStaticDraught": 12.5,
                "Dimension": {"A": 200, "B": 100, "C": 20, "D": 15},
            }
        },
    }

    parsed = parse_ship_static_data(message)

    assert parsed is not None
    assert parsed["is_target_type"] is True
    assert parsed["name"] == "SAMPLE HORIZON"
    assert parsed["callsign"] == "OXKJ2"
    assert parsed["destination"] == "TRMER"
    assert parsed["length_m"] == 300
    assert parsed["width_m"] == 35
    assert parsed["flag_country"] == "TR"


def test_parse_ship_static_data_marks_non_target() -> None:
    message = {
        "MessageType": "ShipStaticData",
        "MetaData": {"MMSI": 271001234},
        "Message": {"ShipStaticData": {"UserID": 271001234, "Type": 60}},
    }

    parsed = parse_ship_static_data(message)

    assert parsed is not None
    assert parsed["is_target_type"] is False
