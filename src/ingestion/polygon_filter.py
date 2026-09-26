"""Prepared Shapely polygon filter."""

from __future__ import annotations

from shapely.geometry import Point, Polygon
from shapely.prepared import PreparedGeometry, prep

from config.polygon_coords import POLYGON_COORDINATES


class PolygonFilter:
    """Fast in-memory point-in-polygon checker."""

    def __init__(self) -> None:
        self.polygon: Polygon = Polygon(POLYGON_COORDINATES)
        if not self.polygon.is_valid:
            self.polygon = self.polygon.buffer(0)
        self.prepared: PreparedGeometry = prep(self.polygon)

    def contains(self, lon: float, lat: float) -> bool:
        """Return whether a lon/lat point is inside or on the polygon."""

        point = Point(lon, lat)
        return bool(self.prepared.contains(point) or self.prepared.covers(point))


polygon_filter = PolygonFilter()
