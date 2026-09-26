from src.ingestion.polygon_filter import PolygonFilter


def test_polygon_contains_marmara_point() -> None:
    polygon = PolygonFilter()

    assert polygon.contains(28.95, 40.75)


def test_polygon_rejects_far_outside_point() -> None:
    polygon = PolygonFilter()

    assert not polygon.contains(10.0, 50.0)
