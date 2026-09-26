# AIS Tracker

Real-time AIS vessel traffic ingestion and analytics for the seas around Turkey.

This project consumes the AISStream.io WebSocket feed, applies two-stage spatial
filtering, stores cargo and tanker traffic in PostgreSQL/PostGIS, and exports
analytics-ready datasets for regional maritime traffic analysis.

![AIS position distribution](docs/assets/position_distribution.png)

## Highlights

- Real-time AISStream.io ingestion with reconnect/backoff handling.
- Cargo and tanker filtering for AIS ship types 70-89.
- Two-stage geofencing: AISStream bounding box plus exact Shapely polygon checks.
- PostgreSQL/PostGIS schema for vessels, voyages, positions, ports, and tracks.
- Monthly range partitioning for the high-volume `positions` table.
- COPY-based batch writes with database-level deduplication.
- Region-scoped voyage detection and stale-voyage closing.
- Folium live map export for the latest vessel positions.
- CSV export plus automated data-quality and coverage analysis.
- Unit tests for parser, polygon filtering, and MMSI MID lookup behavior.

## Sample Results

A multi-hour live capture produced:

| Metric | Value |
| --- | ---: |
| Positions | 62,736 |
| Unique vessels | 907 |
| Voyages | 907 |
| Capture span | 9.72 hours |
| Positions inside configured polygon | 100% |

Subregion distribution from the sample capture:

![Positions by maritime subregion](docs/assets/region_distribution.png)

Hourly traffic and cleaned speed distribution:

![Hourly traffic](docs/assets/hourly_traffic.png)

![Clean SOG distribution](docs/assets/sog_distribution_clean.png)

The generated sample report is available at
[`docs/sample_analysis_report.md`](docs/sample_analysis_report.md).

## Architecture

```mermaid
flowchart LR
    A[AISStream.io WebSocket] -->|bounding box| B[websocket_client]
    B --> C[parser]
    C --> D{polygon_filter}
    D -->|inside + target MMSI| E[VoyageDetector]
    D -->|outside or non-target| X[dropped]
    E --> F[PositionBatcher]
    C -->|ShipStaticData| G[VesselStaticBatcher]
    F --> H[(PostgreSQL + PostGIS)]
    G --> H
    H --> I[map export + CSV analysis]
```

The ingestion loop is single-process and `asyncio`-driven. WebSocket I/O stays on
the event loop while blocking database writes run via `asyncio.to_thread`, so
message decoding does not stall during batch flushes.

## Data Model

The schema follows the natural split in AIS data:

| Table | Grain | Purpose |
| --- | --- | --- |
| `vessels` | One row per MMSI | Persistent vessel identity: name, IMO, callsign, type, dimensions, flag. |
| `voyages` | One row per regional visit | Entry/exit state, declared AIS voyage fields, and closed-voyage aggregates. |
| `positions` | One row per position report | Dynamic AIS stream, partitioned by month. |
| `ports` | Reference ports | World Port Index ports inside the tracking polygon. |
| `port_calls` | Derived events | Planned arrival/departure inference output. |
| `voyage_tracks` | Derived geometry | Planned reconstructed/interpolated voyage tracks. |

Key design choices:

- MMSI is the vessel primary key because all AIS messages are keyed by MMSI.
- `positions` uses a composite primary key that includes `recorded_at` for native
  PostgreSQL partitioning.
- The hot `positions` path intentionally avoids foreign keys; integrity is handled
  by the ingestion layer and analytical reconciliation queries.
- Raw AIS fields and derived analytics are kept separate.

## Data Quality Rules

AIS contains protocol sentinel values that should not be treated as real
measurements. The parser and export layer handle the most important ones:

| Field | Sentinel | Meaning |
| --- | ---: | --- |
| `sog` | `102.3` | Speed over ground not available |
| `cog` | `360` | Course over ground not available |
| `heading` | `511` | True heading not available |
| `nav_status` | `15` | Undefined navigation status |

The analysis script also flags mixed timestamp precision, whitespace-padded
vessel names, duplicate `(mmsi, recorded_at)` keys, density concentration, and
subregion coverage imbalance.

## Tech Stack

| Layer | Choice |
| --- | --- |
| Language | Python 3.11 / 3.12 |
| Database | PostgreSQL 14+ with PostGIS |
| Feed | AISStream.io WebSocket API |
| DB driver | `psycopg2` with threaded pooling and COPY |
| Geometry | Shapely and PostGIS |
| Logging | structlog |
| Map export | Folium / Leaflet |
| Analysis | pandas, NumPy, matplotlib |
| Tests | pytest |

## Quickstart

Start PostgreSQL/PostGIS:

```bash
docker compose up -d postgres
```

Create a virtual environment and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `AISSTREAM_API_KEY` in `.env`, then initialize the database:

```bash
python scripts/init_db.py
```

Run ingestion:

```bash
python main.py
```

Run tests:

```bash
pytest
```

## Verification and Exports

Print core database metrics:

```bash
python scripts/verify_data.py
```

Export analytics CSVs:

```bash
python scripts/export_datasets.py
```

Generate the offline analysis report and charts:

```bash
python scripts/analyze_exports.py
```

Render the latest vessel positions to a Folium HTML map:

```bash
python scripts/export_latest_map.py --minutes 120 --limit 1000
```

## Maintenance

Create the next monthly partition before the month turns:

```bash
python scripts/create_next_partition.py
```

Close voyages with no recent positions and back-fill aggregate metrics:

```bash
python scripts/close_inactive_voyages.py
```

Report or purge non-target vessels that were captured before static type data
arrived:

```bash
python scripts/purge_non_target_vessels.py
python scripts/purge_non_target_vessels.py --execute
```

Refresh World Port Index seed data:

```bash
python scripts/generate_wpi_ports_sql.py
python scripts/init_db.py
```

## Project Structure

```text
ais-tracker/
|-- main.py
|-- config/
|   |-- settings.py
|   |-- polygon_coords.py
|   |-- ship_type_codes.py
|   `-- mid_country_map.py
|-- src/
|   |-- ingestion/
|   |   |-- websocket_client.py
|   |   |-- parser.py
|   |   |-- polygon_filter.py
|   |   `-- batcher.py
|   |-- analytics/
|   |   |-- voyage_detector.py
|   |   `-- port_call_inference.py
|   |-- db/
|   |   |-- connection.py
|   |   `-- queries.py
|   `-- utils/
|       `-- logging.py
|-- sql/
|-- scripts/
|-- tests/
|-- docs/
`-- docker-compose.yml
```

## Roadmap

- [x] Real-time ingestion, parser, and polygon filtering
- [x] Three-tier vessel/voyage/position schema
- [x] Monthly partitioning and spatial indexing
- [x] COPY-based batch insert path
- [x] Live map export
- [x] CSV exports and automated data-quality analysis
- [ ] Port-call inference from speed and port proximity
- [ ] Voyage-track interpolation for coverage gaps
- [ ] Materialized views for latest-position and traffic dashboards
- [ ] Optional TimescaleDB retention/compression experiments
- [ ] External vessel enrichment for owner/operator/build metadata

## Known Limitations

- The live feed depends on AISStream.io availability and terrestrial receiver
  coverage.
- Positions are stored only after a vessel is confirmed as cargo or tanker from
  static AIS data.
- Voyage boundaries are currently inferred from signal silence, not exact polygon
  crossing events.
- Port-call inference and voyage-track interpolation are scaffolded but not yet
  implemented.

## Data and Legal Notice

- This repository contains source code only. Raw AIS data captured from the feed
  (positions, vessel registry, voyages) is not published; the charts and sample
  report under `docs/` contain aggregate statistics with vessel identifiers masked.
- AIS data is obtained from AISStream.io with your own API key and is subject to
  AISStream.io's terms and connection limits. This project is not affiliated with
  or endorsed by AISStream.io.
- Keep your API key server-side in `.env`; never commit it or expose it to a browser.
- AIS reports can be incomplete, delayed, or spoofed. This project is for research
  and education and must not be used for navigation or safety-critical decisions.
- If you store or share AIS data, you are responsible for complying with applicable
  data-protection law (for example GDPR or KVKK), since AIS records can relate to
  identifiable persons in some cases.

## Acknowledgements

- AISStream.io for the live AIS WebSocket feed.
- NGA World Port Index for open reference port data.
- PostgreSQL, PostGIS, Shapely, Folium, and the Python data ecosystem.
