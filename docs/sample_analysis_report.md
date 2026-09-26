# AIS Export Data Analysis

This report is generated from the CSV datasets under `exports/`. The goal is not
only to count rows, but to inspect the exports like an analyst: data quality,
spatial coverage, behavioral metrics, and suspicious values are separated before
any story is told from the data.

## 1. Data Inventory

| File | Rows | Size KB |
| --- | ---: | ---: |
| `fleet_by_flag.csv` | 55 | 0.3 |
| `fleet_by_type.csv` | 2 | 0.0 |
| `hourly_traffic.csv` | 10 | 0.3 |
| `nav_status_distribution.csv` | 9 | 0.3 |
| `position_density_grid.csv` | 1,691 | 24.2 |
| `positions.csv` | 62,736 | 7,060.7 |
| `vessel_activity.csv` | 907 | 98.2 |
| `vessels.csv` | 929 | 111.2 |
| `voyages.csv` | 907 | 159.5 |

Main raw table `positions.csv`: **62,736 positions**,
**907 unique vessels**,
**907 voyages**. Capture window:
**2026-07-01 02:03:26 +03 - 2026-07-01 11:46:53 +03**
or approximately **9.72 hours**.

Analyst note: this dataset is a live capture sample of roughly 10 hours, not a
long-term regional traffic baseline. It can answer "where was this capture
concentrated?", but it should not be used as a yearly traffic distribution yet.

## 2. Quality Checks

| Check | Value | Status | Comment |
| --- | ---: | --- | --- |
| hourly_traffic sum | 62736 | OK | Hourly aggregate should reconcile to raw positions. |
| nav_status sum | 62736 | OK | Navigation-status aggregate should reconcile to raw rows. |
| fleet_by_type sum | 929 | OK | Fleet type summary should reconcile to the vessel table. |
| density_grid sum | 62736 | OK | Spatial density grid should preserve the raw position count. |
| duplicate mmsi+recorded_at | 0 | OK | CSV-side reflection of the database uniqueness rule. |
| positions inside bounding box | 100.0% | OK | Share of exported positions inside the AISStream subscription box. |
| positions inside polygon | 100.0% | OK | Share of exported positions inside the exact Shapely polygon. |
| voyage position_count mismatch | 0 | OK | Voyages.position_count compared with a positions groupby. |
| mixed timestamp precision | 62,735 with micros, 1 without | INFO | The same timestamp column contains mixed fractional-second precision. |

Important findings:

- `recorded_at` contains mixed timestamp precision. Some values have fractional
  seconds, one is second-level only. Use `format="mixed"` when parsing with pandas.
- **677** vessel names have leading or trailing spaces.
  Apply `strip()` before joins, search, and visual labels.
- Exported positions are inside both the AISStream bounding box and the exact
  polygon, which supports the two-stage geofence implementation.

## 3. Spatial Distribution

Coordinate range:

- Latitude: **30.929 - 46.503**
- Longitude: **20.919 - 41.683**

Subregion summary:

| Region | Positions | Vessels | Share |
| --- | ---: | ---: | ---: |
| Suez/Levant/East Med | 28,012 | 402 | 44.65% |
| Aegean | 18,269 | 222 | 29.12% |
| Black Sea | 9,451 | 139 | 15.06% |
| Marmara/Straits | 5,373 | 138 | 8.56% |
| Turkish Med | 1,620 | 31 | 2.58% |
| Other/edge | 11 | 4 | 0.02% |

The top 10 density-grid cells contain **26.81%** of
all positions; the top 50 cells contain **48.40%**.

Top 10 density-grid cells:

| Lon bin | Lat bin | Positions | Vessels |
| ---: | ---: | ---: | ---: |
| 23.6 | 38.0 | 3,110 | 56 |
| 23.6 | 37.9 | 2,255 | 54 |
| 23.5 | 38.0 | 2,080 | 35 |
| 28.9 | 41.0 | 1,850 | 50 |
| 35.0 | 32.8 | 1,844 | 22 |
| 32.3 | 31.5 | 1,532 | 44 |
| 23.5 | 37.9 | 1,308 | 22 |
| 35.0 | 32.9 | 1,240 | 19 |
| 32.3 | 31.6 | 915 | 20 |
| 28.9 | 40.9 | 688 | 38 |

Analyst note: the capture is not confined to one tiny area, but the density is
uneven. Short capture duration, high-frequency reporting near ports/anchorages,
and terrestrial receiver coverage differences should be read together. The
southern coast of Turkey is weakly represented in this sample.

## 4. Time and Signal Continuity

- Hourly totals reconcile to the raw position count.
- Hourly position volume ranges from **4,308** to
  **8,112**.
- The median per-vessel gap between consecutive messages is
  **173.8 seconds**; p95 is
  **1,120.7 seconds**.

Analyst note: AIS messages do not arrive like a metronome. Moving vessels report
more often, while anchored/moored vessels can be sparse or duplicated across
receivers. Expected message frequency depends on vessel state.

## 5. AIS Sentinel Values and Speed Interpretation

Some AIS values are protocol sentinels, not real measurements. In this dataset:

- `sog = 102.3`: **33** rows (**0.05%**)
- `sog > 40`: **42** rows (**0.07%**)
- `heading = 511`: **6,010** rows (**9.58%**)
- `cog = 360`: **2,113** rows (**3.37%**)
- `nav_status = 15`: **410** rows (**0.65%**)

Voyages with the largest difference between dirty and cleaned `avg_sog`:

| Voyage | MMSI | Vessel | Type | Avg SOG | Clean Avg SOG | Max SOG | Clean Max SOG |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |
| 1310 | 613xxxxxx | Vessel A | Tanker | 85.27 | 0.10 | 102.3 | 0.1 |
| 432 | 375xxxxxx | Vessel B | Cargo | 37.10 | 7.46 | 102.3 | 8.7 |
| 1098 | 629xxxxxx | Vessel C | Cargo | 14.67 | 0.07 | 102.3 | 0.1 |
| 118 | 352xxxxxx | Vessel D | Cargo | 16.76 | 8.21 | 102.3 | 8.8 |
| 554 | 352xxxxxx | Vessel E | Cargo | 3.63 | 0.00 | 102.3 | 0.0 |
| 1495 | 511xxxxxx | Vessel F | Cargo | 7.99 | 5.79 | 102.3 | 38.8 |
| 1149 | 273xxxxxx | Vessel G | Tanker | 2.22 | 0.13 | 102.2 | 3.3 |
| 1218 | 667xxxxxx | Vessel H | Tanker | 2.32 | 0.24 | 102.3 | 6.0 |

Vessel identifiers are masked in this published sample; only the MID (flag) prefix
of each MMSI is kept.

Analyst note: if voyage `avg_sog` and `max_sog` are computed before removing
sentinels, physically impossible stories appear, such as a merchant vessel with
an 85-knot average. The pipeline now treats `102.3`, `511`, and `360` as unknowns
for future ingestion and export metrics.

## 6. Fleet and Metadata

- Vessel table: **929** vessels.
- Type distribution: Cargo **607**,
  Tanker **322**.
- Missing IMO: **7**.
- Missing flag: **15**.
- Missing or non-positive length: **15**.
- Missing or non-positive width: **16**.

Top flags:

| Flag | Vessels |
| --- | ---: |
| PA | 124 |
| LR | 123 |
| MH | 76 |
| GR | 72 |
| TR | 44 |
| MT | 43 |
| SL | 36 |
| KN | 34 |
| CM | 28 |
| PW | 25 |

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
