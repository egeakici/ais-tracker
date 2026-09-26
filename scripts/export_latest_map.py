"""Export the latest vessel positions to a Folium HTML map."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path
from typing import Any

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings


try:
    import folium
except ImportError as exc:  # pragma: no cover - only hit when dependency is missing locally.
    raise SystemExit(
        "folium is not installed. Run: pip install folium==0.16.0"
    ) from exc


def fetch_latest_positions(
    conn: psycopg2.extensions.connection,
    *,
    minutes: int,
    limit: int,
) -> list[tuple[Any, ...]]:
    """Fetch one latest position per vessel from the requested time window."""

    with conn.cursor() as cur:
        cur.execute(
            """
            WITH latest AS (
                SELECT DISTINCT ON (p.mmsi)
                    p.mmsi,
                    v.name,
                    v.ship_type_text,
                    v.is_target_type,
                    p.recorded_at,
                    p.lat,
                    p.lon,
                    p.sog,
                    p.cog,
                    p.heading,
                    p.nav_status
                FROM positions p
                JOIN vessels v ON v.mmsi = p.mmsi
                WHERE p.recorded_at >= NOW() - (%s * INTERVAL '1 minute')
                  AND v.ship_type BETWEEN 70 AND 89
                ORDER BY p.mmsi, p.recorded_at DESC
            )
            SELECT
                mmsi,
                name,
                ship_type_text,
                is_target_type,
                recorded_at,
                lat,
                lon,
                sog,
                cog,
                heading,
                nav_status
            FROM latest
            ORDER BY recorded_at DESC
            LIMIT %s
            """,
            (minutes, limit),
        )
        return list(cur.fetchall())


def fetch_regions(conn: psycopg2.extensions.connection) -> list[tuple[str, str | None]]:
    """Fetch region polygons as GeoJSON."""

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT name, ST_AsGeoJSON(boundary::geometry)
            FROM regions
            ORDER BY name
            """
        )
        return list(cur.fetchall())


def _marker_color(ship_type_text: str | None, is_target_type: bool | None) -> str:
    """Return a marker color for a vessel type."""

    if is_target_type is False:
        return "gray"
    if ship_type_text == "Tanker":
        return "red"
    if ship_type_text == "Cargo":
        return "blue"
    return "cadetblue"


def create_map(
    *,
    rows: list[tuple[Any, ...]],
    regions: list[tuple[str, str | None]],
    output_path: Path,
    refresh_seconds: int | None,
) -> None:
    """Create and save a Folium map."""

    if rows:
        avg_lat = sum(float(row[5]) for row in rows) / len(rows)
        avg_lon = sum(float(row[6]) for row in rows) / len(rows)
        center = [avg_lat, avg_lon]
        zoom_start = 6
    else:
        center = [38.8, 29.0]
        zoom_start = 5

    vessel_map = folium.Map(
        location=center,
        zoom_start=zoom_start,
        tiles=None,
        control_scale=True,
    )

    folium.TileLayer(
        tiles=(
            "https://server.arcgisonline.com/ArcGIS/rest/services/"
            "World_Imagery/MapServer/tile/{z}/{y}/{x}"
        ),
        attr=(
            "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, "
            "and the GIS User Community"
        ),
        name="Satellite - Esri World Imagery",
        overlay=False,
        control=True,
    ).add_to(vessel_map)

    folium.TileLayer(
        tiles="OpenStreetMap",
        name="Street Map - OpenStreetMap",
        overlay=False,
        control=True,
    ).add_to(vessel_map)

    if refresh_seconds:
        vessel_map.get_root().header.add_child(
            folium.Element(f'<meta http-equiv="refresh" content="{refresh_seconds}">')
        )

    for region_name, geojson_text in regions:
        if not geojson_text:
            continue
        folium.GeoJson(
            json.loads(geojson_text),
            name=region_name,
            style_function=lambda _feature: {
                "color": "#38bdf8",
                "weight": 3,
                "fillColor": "#0ea5e9",
                "fillOpacity": 0.08,
            },
            tooltip=region_name,
        ).add_to(vessel_map)

    for row in rows:
        (
            mmsi,
            name,
            ship_type_text,
            is_target_type,
            recorded_at,
            lat,
            lon,
            sog,
            cog,
            heading,
            nav_status,
        ) = row

        display_name = (name or "Unknown").strip() or "Unknown"
        marker_color = _marker_color(ship_type_text, is_target_type)
        popup_html = f"""
        <b>{display_name}</b><br>
        MMSI: {mmsi}<br>
        Type: {ship_type_text or "Unknown"}<br>
        Target cargo/tanker: {is_target_type}<br>
        Time: {recorded_at}<br>
        SOG: {sog}<br>
        COG: {cog}<br>
        Heading: {heading}<br>
        Nav status: {nav_status}
        """

        folium.Marker(
            location=[float(lat), float(lon)],
            popup=folium.Popup(popup_html, max_width=320),
            tooltip=f"{display_name} ({mmsi})",
            icon=folium.Icon(color=marker_color, icon="ship", prefix="fa"),
        ).add_to(vessel_map)

    folium.LayerControl().add_to(vessel_map)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    vessel_map.save(output_path)


def main() -> int:
    """CLI entry point."""

    parser = argparse.ArgumentParser(description="Export latest AIS positions to an HTML map.")
    parser.add_argument("--minutes", type=int, default=120, help="Lookback window in minutes.")
    parser.add_argument("--limit", type=int, default=1000, help="Maximum vessels to show.")
    parser.add_argument("--output", default="maps/latest_positions.html", help="HTML output path.")
    parser.add_argument("--open", action="store_true", help="Open the generated map in a browser.")
    parser.add_argument("--refresh", type=int, default=0, help="Browser auto-refresh interval in seconds.")
    args = parser.parse_args()

    settings = load_settings()
    output_path = Path(args.output).resolve()
    with psycopg2.connect(settings.database_url) as conn:
        rows = fetch_latest_positions(
            conn,
            minutes=args.minutes,
            limit=args.limit,
        )
        regions = fetch_regions(conn)

    create_map(
        rows=rows,
        regions=regions,
        output_path=output_path,
        refresh_seconds=args.refresh or None,
    )

    print(f"Map created: {output_path}")
    print(f"Vessels shown: {len(rows)}")
    if args.open:
        webbrowser.open(output_path.as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
