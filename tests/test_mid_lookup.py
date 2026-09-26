from config.mid_country_map import country_for_mmsi


def test_country_for_turkish_mmsi() -> None:
    assert country_for_mmsi(271001234) == "TR"


def test_country_for_unknown_or_invalid_mmsi() -> None:
    assert country_for_mmsi(999001234) is None
    assert country_for_mmsi("ab") is None
