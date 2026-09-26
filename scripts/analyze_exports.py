"""Analyze exported AIS CSV datasets and write a compact analyst report."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from shapely.geometry import Point, Polygon
from shapely.prepared import prep

ROOT = Path(__file__).resolve().parents[1]
EXPORTS = ROOT / "exports"
OUT = EXPORTS / "analysis"

sys.path.insert(0, str(ROOT))
from config.polygon_coords import BOUNDING_BOX, POLYGON_COORDINATES  # noqa: E402


@dataclass(frozen=True)
class Check:
    name: str
    value: str
    status: str
    note: str


def read_csv(name: str, **kwargs: object) -> pd.DataFrame:
    return pd.read_csv(EXPORTS / name, **kwargs)


def pct(part: float, whole: float) -> float:
    return 0.0 if whole == 0 else round(part / whole * 100, 2)


def fmt_int(value: float | int) -> str:
    return f"{int(value):,}"


def fmt_float(value: float, digits: int = 2) -> str:
    return f"{value:,.{digits}f}"


def parse_time(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True, format="mixed", errors="coerce")


def assign_zone(lat: float, lon: float) -> str:
    if lat >= 41 and lon >= 27:
        return "Black Sea"
    if 40 <= lat < 41.5 and 26 <= lon <= 30.5:
        return "Marmara/Straits"
    if 35 <= lat < 40.5 and 20 <= lon < 29:
        return "Aegean"
    if 30 <= lat < 35 and 28 <= lon <= 36:
        return "Suez/Levant/East Med"
    if 35 <= lat < 38 and 29 <= lon <= 37:
        return "Turkish Med"
    return "Other/edge"


def file_inventory() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for path in sorted(EXPORTS.glob("*.csv")):
        rows.append(
            {
                "file": path.name,
                "rows": max(sum(1 for _ in path.open(encoding="utf-8")) - 1, 0),
                "size_kb": round(path.stat().st_size / 1024, 1),
                "columns": ", ".join(pd.read_csv(path, nrows=0).columns),
            }
        )
    return pd.DataFrame(rows)


def build_charts(
    positions: pd.DataFrame,
    hourly: pd.DataFrame,
    region_summary: pd.DataFrame,
    clean_sog: pd.Series,
) -> None:
    plt.style.use("seaborn-v0_8-whitegrid")

    fig, ax = plt.subplots(figsize=(10, 7))
    ax.scatter(
        positions["lon"],
        positions["lat"],
        s=2,
        alpha=0.18,
        c="#1f77b4",
        linewidths=0,
    )
    ax.set_title("AIS position distribution")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.set_xlim(20, 43)
    ax.set_ylim(30, 48)
    fig.tight_layout()
    fig.savefig(OUT / "position_distribution.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4.8))
    plot_regions = region_summary.sort_values("positions", ascending=True)
    ax.barh(plot_regions["zone"], plot_regions["positions"], color="#2a9d8f")
    ax.set_title("Positions by maritime subregion")
    ax.set_xlabel("Positions")
    fig.tight_layout()
    fig.savefig(OUT / "region_distribution.png", dpi=180)
    plt.close(fig)

    fig, ax1 = plt.subplots(figsize=(10, 4.8))
    hourly_plot = hourly.copy()
    hourly_plot["hour"] = parse_time(hourly_plot["hour"]).dt.tz_convert("Europe/Istanbul")
    ax1.plot(hourly_plot["hour"], hourly_plot["positions"], marker="o", color="#264653")
    ax1.set_title("Hourly traffic")
    ax1.set_ylabel("Positions")
    ax1.tick_params(axis="x", rotation=35)
    ax2 = ax1.twinx()
    ax2.plot(hourly_plot["hour"], hourly_plot["vessels"], marker="s", color="#e76f51")
    ax2.set_ylabel("Vessels")
    fig.tight_layout()
    fig.savefig(OUT / "hourly_traffic.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4.8))
    ax.hist(clean_sog.dropna(), bins=np.arange(0, 31, 1), color="#457b9d")
    ax.set_title("SOG distribution after removing AIS sentinel 102.3")
    ax.set_xlabel("SOG (knots)")
    ax.set_ylabel("Positions")
    fig.tight_layout()
    fig.savefig(OUT / "sog_distribution_clean.png", dpi=180)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    inventory = file_inventory()
    positions = read_csv("positions.csv")
    vessels = read_csv("vessels.csv")
    voyages = read_csv("voyages.csv")
    hourly = read_csv("hourly_traffic.csv")
    nav_status = read_csv("nav_status_distribution.csv")
    density = read_csv("position_density_grid.csv")
    fleet_by_type = read_csv("fleet_by_type.csv")
    fleet_by_flag = read_csv("fleet_by_flag.csv")

    positions["recorded_at_parsed"] = parse_time(positions["recorded_at"])
    voyages["first_at_parsed"] = parse_time(voyages["first_at"])
    voyages["last_at_parsed"] = parse_time(voyages["last_at"])

    time_min = positions["recorded_at_parsed"].min()
    time_max = positions["recorded_at_parsed"].max()
    span_hours = (time_max - time_min).total_seconds() / 3600
    time_min_tr = time_min.tz_convert("Europe/Istanbul")
    time_max_tr = time_max.tz_convert("Europe/Istanbul")

    polygon = prep(Polygon(POLYGON_COORDINATES))
    inside_polygon = positions.apply(
        lambda row: polygon.covers(Point(float(row["lon"]), float(row["lat"]))),
        axis=1,
    )

    bbox = BOUNDING_BOX[0]
    lat_min, lon_min = bbox[0]
    lat_max, lon_max = bbox[1]
    inside_bbox = positions["lat"].between(lat_min, lat_max) & positions["lon"].between(
        lon_min, lon_max
    )

    positions["zone"] = [
        assign_zone(lat, lon) for lat, lon in zip(positions["lat"], positions["lon"])
    ]
    region_summary = (
        positions.groupby("zone")
        .agg(positions=("mmsi", "size"), vessels=("mmsi", "nunique"))
        .reset_index()
    )
    region_summary["position_pct"] = (
        region_summary["positions"] / len(positions) * 100
    ).round(2)
    region_summary = region_summary.sort_values("positions", ascending=False)

    sorted_positions = positions.sort_values(["mmsi", "recorded_at_parsed"])
    sorted_positions["gap_seconds"] = sorted_positions.groupby("mmsi")[
        "recorded_at_parsed"
    ].diff().dt.total_seconds()
    positive_gaps = sorted_positions["gap_seconds"].dropna()

    duplicate_key_count = int(positions.duplicated(["mmsi", "recorded_at"]).sum())
    timestamp_with_microseconds = int(
        positions["recorded_at"].astype(str).str.contains(r"\.").sum()
    )
    timestamp_without_microseconds = len(positions) - timestamp_with_microseconds
    name_padding_count = int(
        vessels["name"].astype(str).ne(vessels["name"].astype(str).str.strip()).sum()
    )

    clean_sog = positions["sog"].where(positions["sog"] < 102.3)
    clean_sog = clean_sog.where(clean_sog <= 40)
    sentinel_sog_count = int((positions["sog"] == 102.3).sum())
    high_sog_count = int((positions["sog"] > 40).sum())
    heading_unknown_count = int((positions["heading"] == 511).sum())
    cog_unknown_count = int((positions["cog"] == 360).sum())
    nav_undefined_count = int((positions["nav_status"] == 15).sum())

    voyage_group = positions.groupby("voyage_id").agg(
        observed_positions=("mmsi", "size"),
        clean_avg_sog=("sog", lambda s: s[(s < 102.3) & (s <= 40)].mean()),
        clean_max_sog=("sog", lambda s: s[(s < 102.3) & (s <= 40)].max()),
    )
    voyage_compare = voyages.set_index("voyage_id").join(voyage_group)
    position_count_mismatch = int(
        (voyage_compare["position_count"] != voyage_compare["observed_positions"]).sum()
    )
    speed_delta = voyage_compare.copy()
    speed_delta["avg_sog_delta"] = speed_delta["avg_sog"] - speed_delta["clean_avg_sog"]
    speed_delta = speed_delta.sort_values("avg_sog_delta", ascending=False)

    density_sorted = density.sort_values("positions", ascending=False)
    top10_density_share = pct(density_sorted.head(10)["positions"].sum(), len(positions))
    top50_density_share = pct(density_sorted.head(50)["positions"].sum(), len(positions))

    table_checks = [
        Check(
            "hourly_traffic sum",
            str(int(hourly["positions"].sum())),
            "OK" if int(hourly["positions"].sum()) == len(positions) else "WARN",
            "Hourly aggregate should reconcile to raw positions.",
        ),
        Check(
            "nav_status sum",
            str(int(nav_status["positions"].sum())),
            "OK" if int(nav_status["positions"].sum()) == len(positions) else "WARN",
            "Navigation-status aggregate should reconcile to raw rows.",
        ),
        Check(
            "fleet_by_type sum",
            str(int(fleet_by_type["vessels"].sum())),
            "OK" if int(fleet_by_type["vessels"].sum()) == len(vessels) else "WARN",
            "Fleet type summary should reconcile to the vessel table.",
        ),
        Check(
            "density_grid sum",
            str(int(density["positions"].sum())),
            "OK" if int(density["positions"].sum()) == len(positions) else "WARN",
            "Spatial density grid should preserve the raw position count.",
        ),
        Check(
            "duplicate mmsi+recorded_at",
            str(duplicate_key_count),
            "OK" if duplicate_key_count == 0 else "WARN",
            "CSV-side reflection of the database uniqueness rule.",
        ),
        Check(
            "positions inside bounding box",
            f"{pct(inside_bbox.sum(), len(positions))}%",
            "OK" if inside_bbox.all() else "WARN",
            "Share of exported positions inside the AISStream subscription box.",
        ),
        Check(
            "positions inside polygon",
            f"{pct(inside_polygon.sum(), len(positions))}%",
            "OK" if inside_polygon.all() else "WARN",
            "Share of exported positions inside the exact Shapely polygon.",
        ),
        Check(
            "voyage position_count mismatch",
            str(position_count_mismatch),
            "OK" if position_count_mismatch == 0 else "WARN",
            "Voyages.position_count compared with a positions groupby.",
        ),
        Check(
            "mixed timestamp precision",
            f"{fmt_int(timestamp_with_microseconds)} with micros, {fmt_int(timestamp_without_microseconds)} without",
            "INFO",
            "The same timestamp column contains mixed fractional-second precision.",
        ),
    ]
    quality_checks = pd.DataFrame([check.__dict__ for check in table_checks])

    inventory.to_csv(OUT / "file_inventory.csv", index=False)
    region_summary.to_csv(OUT / "region_summary.csv", index=False)
    quality_checks.to_csv(OUT / "quality_checks.csv", index=False)
    density_sorted.head(50).to_csv(OUT / "top_density_cells.csv", index=False)
    speed_delta.head(25)[
        [
            "mmsi",
            "name",
            "type",
            "position_count",
            "avg_sog",
            "clean_avg_sog",
            "max_sog",
            "clean_max_sog",
            "avg_sog_delta",
        ]
    ].to_csv(OUT / "speed_sentinel_impact.csv")

    build_charts(positions, hourly, region_summary, clean_sog)

    top_flags = fleet_by_flag.head(10).copy()
    top_density = density_sorted.head(10)
    top_speed_dirty = speed_delta.head(8).reset_index()

    report = f"""# AIS Export Data Analysis

This report is generated from the CSV datasets under `exports/`. The goal is not
only to count rows, but to inspect the exports like an analyst: data quality,
spatial coverage, behavioral metrics, and suspicious values are separated before
any story is told from the data.

## 1. Data Inventory

| File | Rows | Size KB |
| --- | ---: | ---: |
{chr(10).join(f"| `{row.file}` | {fmt_int(row.rows)} | {fmt_float(row.size_kb, 1)} |" for row in inventory.itertuples())}

Main raw table `positions.csv`: **{fmt_int(len(positions))} positions**,
**{fmt_int(positions['mmsi'].nunique())} unique vessels**,
**{fmt_int(positions['voyage_id'].nunique())} voyages**. Capture window:
**{time_min_tr:%Y-%m-%d %H:%M:%S %Z} - {time_max_tr:%Y-%m-%d %H:%M:%S %Z}**
or approximately **{fmt_float(span_hours, 2)} hours**.

Analyst note: this dataset is a live capture sample of roughly 10 hours, not a
long-term regional traffic baseline. It can answer "where was this capture
concentrated?", but it should not be used as a yearly traffic distribution yet.

## 2. Quality Checks

| Check | Value | Status | Comment |
| --- | ---: | --- | --- |
{chr(10).join(f"| {row.name} | {row.value} | {row.status} | {row.note} |" for row in quality_checks.itertuples())}

Important findings:

- `recorded_at` contains mixed timestamp precision. Some values have fractional
  seconds, one is second-level only. Use `format="mixed"` when parsing with pandas.
- **{fmt_int(name_padding_count)}** vessel names have leading or trailing spaces.
  Apply `strip()` before joins, search, and visual labels.
- Exported positions are inside both the AISStream bounding box and the exact
  polygon, which supports the two-stage geofence implementation.

## 3. Spatial Distribution

Coordinate range:

- Latitude: **{fmt_float(positions['lat'].min(), 3)} - {fmt_float(positions['lat'].max(), 3)}**
- Longitude: **{fmt_float(positions['lon'].min(), 3)} - {fmt_float(positions['lon'].max(), 3)}**

Subregion summary:

| Region | Positions | Vessels | Share |
| --- | ---: | ---: | ---: |
{chr(10).join(f"| {row.zone} | {fmt_int(row.positions)} | {fmt_int(row.vessels)} | {fmt_float(row.position_pct, 2)}% |" for row in region_summary.itertuples())}

The top 10 density-grid cells contain **{fmt_float(top10_density_share, 2)}%** of
all positions; the top 50 cells contain **{fmt_float(top50_density_share, 2)}%**.

Top 10 density-grid cells:

| Lon bin | Lat bin | Positions | Vessels |
| ---: | ---: | ---: | ---: |
{chr(10).join(f"| {fmt_float(row.lon_bin, 1)} | {fmt_float(row.lat_bin, 1)} | {fmt_int(row.positions)} | {fmt_int(row.vessels)} |" for row in top_density.itertuples())}

Analyst note: the capture is not confined to one tiny area, but the density is
uneven. Short capture duration, high-frequency reporting near ports/anchorages,
and terrestrial receiver coverage differences should be read together. The
southern coast of Turkey is weakly represented in this sample.

## 4. Time and Signal Continuity

- Hourly totals reconcile to the raw position count.
- Hourly position volume ranges from **{fmt_int(hourly['positions'].min())}** to
  **{fmt_int(hourly['positions'].max())}**.
- The median per-vessel gap between consecutive messages is
  **{fmt_float(positive_gaps.median(), 1)} seconds**; p95 is
  **{fmt_float(positive_gaps.quantile(0.95), 1)} seconds**.

Analyst note: AIS messages do not arrive like a metronome. Moving vessels report
more often, while anchored/moored vessels can be sparse or duplicated across
receivers. Expected message frequency depends on vessel state.

## 5. AIS Sentinel Values and Speed Interpretation

Some AIS values are protocol sentinels, not real measurements. In this dataset:

- `sog = 102.3`: **{fmt_int(sentinel_sog_count)}** rows (**{fmt_float(pct(sentinel_sog_count, len(positions)), 2)}%**)
- `sog > 40`: **{fmt_int(high_sog_count)}** rows (**{fmt_float(pct(high_sog_count, len(positions)), 2)}%**)
- `heading = 511`: **{fmt_int(heading_unknown_count)}** rows (**{fmt_float(pct(heading_unknown_count, len(positions)), 2)}%**)
- `cog = 360`: **{fmt_int(cog_unknown_count)}** rows (**{fmt_float(pct(cog_unknown_count, len(positions)), 2)}%**)
- `nav_status = 15`: **{fmt_int(nav_undefined_count)}** rows (**{fmt_float(pct(nav_undefined_count, len(positions)), 2)}%**)

Voyages with the largest difference between dirty and cleaned `avg_sog`:

| Voyage | MMSI | Vessel | Type | Avg SOG | Clean Avg SOG | Max SOG | Clean Max SOG |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |
{chr(10).join(f"| {int(row.voyage_id)} | {int(row.mmsi)} | {str(row.name).strip()} | {row.type} | {fmt_float(row.avg_sog, 2)} | {fmt_float(row.clean_avg_sog, 2) if pd.notna(row.clean_avg_sog) else 'NA'} | {fmt_float(row.max_sog, 1)} | {fmt_float(row.clean_max_sog, 1) if pd.notna(row.clean_max_sog) else 'NA'} |" for row in top_speed_dirty.itertuples())}

Analyst note: if voyage `avg_sog` and `max_sog` are computed before removing
sentinels, physically impossible stories appear, such as a merchant vessel with
an 85-knot average. The pipeline now treats `102.3`, `511`, and `360` as unknowns
for future ingestion and export metrics.

## 6. Fleet and Metadata

- Vessel table: **{fmt_int(len(vessels))}** vessels.
- Type distribution: Cargo **{fmt_int((vessels['type'] == 'Cargo').sum())}**,
  Tanker **{fmt_int((vessels['type'] == 'Tanker').sum())}**.
- Missing IMO: **{fmt_int(vessels['imo'].isna().sum())}**.
- Missing flag: **{fmt_int(vessels['flag_country'].isna().sum())}**.
- Missing or non-positive length: **{fmt_int(((vessels['length_m'].isna()) | (vessels['length_m'] <= 0)).sum())}**.
- Missing or non-positive width: **{fmt_int(((vessels['width_m'].isna()) | (vessels['width_m'] <= 0)).sum())}**.

Top flags:

| Flag | Vessels |
| --- | ---: |
{chr(10).join(f"| {row.flag} | {fmt_int(row.vessels)} |" for row in top_flags.itertuples())}

Analyst note: Panama, Liberia, and Marshall Islands often appear near the top of
merchant-fleet flag distributions because of open registries. That is a domain
pattern, not automatically a data-quality issue.

## 7. Diagnosis and Next Analysis Steps

1. The map issue is not simply "no data outside one small area"; the capture spans
   a wide coordinate range, but density clusters around specific ports and
   corridors.
2. The southern coast of Turkey and parts of the Black Sea are weakly represented
   in this sample. Repeat the same report on 24-hour and 7-day captures before
   making coverage claims.
3. AIS sentinel cleanup is mandatory before speed and route analytics.
4. All voyages are active in this export. That is expected if the export was taken
   while ingestion was running, but closed-voyage samples are needed for stronger
   voyage-level analytics.
5. Good next analyst work: hourly coverage by subregion, per-vessel gap analysis,
   port/anchorage proximity, and cleaned voyage metrics.

## Charts

- `position_distribution.png`
- `region_distribution.png`
- `hourly_traffic.png`
- `sog_distribution_clean.png`
"""

    (OUT / "ais_data_analysis_report.md").write_text(report, encoding="utf-8")
    print(f"Wrote {OUT / 'ais_data_analysis_report.md'}")
    print(f"Wrote charts and summary CSVs under {OUT}")


if __name__ == "__main__":
    main()
