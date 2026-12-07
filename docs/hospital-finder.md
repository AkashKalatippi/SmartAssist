# Hospital Finder v2

> Hospitals and clinics shown are **OpenStreetMap data only**.  
> SmartAssist never invents hospitals. When OSM has no entry for an area, the
> panel shows an honest empty state with a retry option and a radius-expand suggestion.

## Overview

The Hospital Finder shows nearby hospitals (and clinics as a separate group) sorted
by walking/driving distance from the patient's last known location. No API key or
billing account is required — this uses the public OpenStreetMap Overpass API.

## Endpoints queried

| OSM tag | Result group |
|---------|--------------|
| `amenity=hospital` | Hospitals |
| `healthcare=clinic` | Clinics |

## Radius expansion

| Step | Radius |
|------|--------|
| 1 (default) | Configured `HOSPITAL_SEARCH_RADIUS_METERS` (default 5 km) |
| 2 | 15 km |
| 3 | 30 km |

When a step returns no results, the next radius is tried automatically.
`status=EXPANDED` is returned so the UI can label results with
*"Results within 15 km (expanded from 5 km)"*.

## Result fields

| Field | Source | When absent |
|-------|--------|-------------|
| `name` | `name` or `name:en` tag | "Unnamed hospital" / "Unnamed clinic" |
| `phone` | `phone` or `contact:phone` | `null` |
| `website` | `website` or `contact:website` | `null` |
| `opening_hours` | `opening_hours` tag (raw string) | `null` |
| `has_emergency` | `emergency=yes` tag | `false` |
| `address` | `addr:housenumber`, `addr:street`, `addr:city` | `null` |
| `directions_google` | Computed Google Maps URL | always present |
| `directions_osm` | Computed OSM directions URL | always present |

## Deduplication

1. Remove duplicate OSM ids (same element fetched as node + relation).
2. Remove near-duplicates: same name + within 50 m of an already-added result.

## Stale origin label

When the patient's latest location is > 60 seconds old, the response includes:
```
"origin_label": "Last known location (8 min ago)"
```
The UI displays this next to the search origin marker.

## Caching

Results are cached in-process for **5 minutes** keyed by rounded coordinates
(1 km grid) + radius. Repeated calls within that window skip Overpass entirely.

## Configuration

```
OVERPASS_ENDPOINTS=https://overpass-api.de/api/interpreter,https://lz4.overpass-api.de/api/interpreter
HOSPITAL_SEARCH_RADIUS_METERS=5000
```

## Limitations

- **Overpass availability**: The public Overpass API is community-managed.
  Occasional outages or rate-limiting may occur. The backend fails over between
  configured endpoints and returns `status=PROVIDER_ERROR` (never an HTTP 500) when all fail.
- **OSM completeness**: In rural or less-mapped areas, hospitals may be missing
  from OSM. We never fabricate results — an honest empty state is returned.
- **opening_hours**: OSM `opening_hours` is a free-form syntax (not a boolean).
  We return it raw; the UI displays the raw string rather than parsing it.
