# Geofencing & Safe Zones (Phase 9)

## Purpose

Let a caregiver define circular safe zones for a patient, and
determine — authoritatively, on the backend — whether the patient's
latest known GPS location falls inside or outside them.

## Architecture

```
Caregiver JWT
  → patient_caregivers assignment (Phase 5, unchanged)
    → Safe-zone CRUD (this phase)
      → Neon safe_zones table (Phase 3, unchanged)

Patient latest location (Phase 6/7, unchanged)
  → Haversine distance to each active safe zone (this phase)
    → INSIDE / OUTSIDE per zone, and an overall status
      → GET /api/patients/{patient_id}/geofence/status
        → CaregiverTrackingPage.jsx (Geofence Status panel + map circles)
```

Google Maps visualizes the zones (circles) and lets the caregiver pick
a center; it never decides inside/outside. The backend's Haversine
calculation is authoritative, full stop — a map circle rendered by
the browser is a drawing, not a computation the app trusts.

## Data model

No migration was needed or created this phase. The Phase 3
`safe_zones` table already had everything required:

| Column | Type | Purpose |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID FK → `patients.id`, `ON DELETE RESTRICT` | ownership |
| `name` | varchar(150) | caregiver-chosen label |
| `latitude`, `longitude` | numeric(9,6) | center point |
| `radius_meters` | numeric(9,2), `CHECK (radius_meters > 0)` | zone size |
| `is_active` | boolean | soft on/off switch |
| `created_at`, `updated_at` | timestamptz | standard mutable-entity timestamps |

A safe zone belongs to exactly one patient. A caregiver never owns a
safe zone directly — access is always
`caregiver JWT → patient_caregivers → patient → safe zone`, enforced
by the same `get_authorized_patient` dependency every other
patient-scoped endpoint uses (Phase 5), plus a new
`get_authorized_safe_zone` dependency that additionally confirms a
requested `safe_zone_id` actually belongs to the patient named in the
URL — an authorized caregiver for Patient A cannot reach Patient B's
zone by pairing A's `patient_id` with B's `safe_zone_id`
(`app/api/deps.py`).

## Safe-zone API

| Method | Path | Effect |
|---|---|---|
| POST | `/api/patients/{patient_id}/safe-zones` | create |
| GET | `/api/patients/{patient_id}/safe-zones` | list (active only by default; `?include_inactive=true` for all) |
| GET | `/api/patients/{patient_id}/safe-zones/{safe_zone_id}` | retrieve one |
| PATCH | `/api/patients/{patient_id}/safe-zones/{safe_zone_id}` | partial update |
| DELETE | `/api/patients/{patient_id}/safe-zones/{safe_zone_id}` | **soft** deactivation (`is_active = false`) |

`patient_id` always comes from the authorized URL path, never the
request body — `SafeZoneCreate`/`SafeZoneUpdate` use `extra="forbid"`,
so an attempt to include `patient_id` (or `id`, `created_at`,
`updated_at`) in the body is rejected with 422 rather than silently
ignored, matching the Phase 5 pattern for patients.

`DELETE` never removes the row. It flips `is_active` to `false`,
exactly like Phase 5's patient status pattern — historical
configuration is preserved, and an inactive zone simply stops
participating in geofence evaluation. Nothing about locations, alerts,
or ML records is touched by creating, editing, or deactivating a zone.

### Validation

- **Name:** required, trimmed, non-empty, max 150 characters.
- **Latitude/longitude:** -90..90 / -180..180, rejects NaN/±Infinity —
  identical rule to Phase 6's location validation, implemented once in
  `app/services/geo.py` and reused by both.
- **Radius:** `SAFE_ZONE_MIN_RADIUS_METERS` (default **10m**) to
  `SAFE_ZONE_MAX_RADIUS_METERS` (default **50000m** / 50km),
  configurable via `backend/.env`. 10m is a sensible floor — a zone
  smaller than typical consumer GPS accuracy would be unreliable to
  evaluate. 50km is a sensible ceiling: large enough for a whole
  town/city, deliberately far short of "an entire region," which would
  defeat the purpose of a *safe* zone.

Multiple zones per patient are fully supported; there is no artificial
limit and no duplicate/overlap detection — two zones may overlap or
share a name, which is a legitimate real-world configuration (e.g.
"Home" and "Home — wider" as concentric zones).

## Geofence evaluation

`GET /api/patients/{patient_id}/geofence/status` — caregiver-protected
(`get_authorized_patient`), **read-only**. It never creates an alert,
risk record, or notification; it only answers "what is the current
geographic state," for a later phase to consume.

### Calculation

`app/services/geo.py::calculate_distance_meters` — the Haversine
great-circle formula, using Earth's mean radius (6,371,000m). No
PostGIS, no spatial database extension, no external distance API —
plain trigonometry, independently unit-tested against known reference
distances (e.g. Bangalore↔New York ≈ 13,370km) with a tolerance, since
Haversine itself assumes a perfect sphere and is an approximation.

### The rule

```
distance_meters <= radius_meters  →  INSIDE
distance_meters >  radius_meters  →  OUTSIDE
```

Deterministic — the same inputs always produce the same result, and
the rule is `<=` (not `<`), so a point exactly on the boundary counts
as inside.

### Overall status

Every **active** safe zone is evaluated against the patient's latest
location (inactive zones are skipped entirely — never counted, never
displayed here):

| `overall_status` | When |
|---|---|
| `NO_LOCATION` | The patient has never submitted a location at all |
| `NO_SAFE_ZONE` | A location exists, but there are no active safe zones to check it against |
| `INSIDE` | At least one active zone contains the location |
| `OUTSIDE` | Active zones exist, but none contain the location |

`NO_LOCATION` and `NO_SAFE_ZONE` are deliberately distinct from
`OUTSIDE` — neither means "the patient left a safe zone." One means no
location has been captured yet; the other means there is nothing
configured to evaluate against. Reporting either as `OUTSIDE` would
misrepresent an absence of data as a geographic fact. These are
technical states only, never a medical/risk judgment, and never
trigger anything — see the "Out of scope" section below.

### Response shape

```json
{
  "patient_id": "...",
  "overall_status": "INSIDE",
  "latest_location": { "latitude": 12.9716, "longitude": 77.5946, "accuracy": 8.5, "...": "..." },
  "safe_zones": [
    { "safe_zone_id": "...", "name": "Home", "latitude": 12.9716, "longitude": 77.5946,
      "radius_meters": 500, "distance_meters": 0.0, "status": "INSIDE" },
    { "safe_zone_id": "...", "name": "Far Away Zone", "...": "...", "status": "OUTSIDE" }
  ]
}
```

Every active zone's individual result is always included — never
collapsed into just the overall status — so a caregiver with multiple
zones can see exactly which one(s) currently contain the patient.
`latest_location` is included directly (not just an id) because this
endpoint already fetches that same row to do the calculation;
returning it avoids a second, redundant request when the geofence view
is on screen (see "Polling" below). Accuracy is passed through exactly
as reported — the calculation uses the raw coordinate; a poor-accuracy
reading is never silently adjusted or used to change the geofence
result.

### Efficiency

One query for the latest location (`ORDER BY timestamp DESC LIMIT 1`,
the same Phase 3 index used since Phase 7), one query for active
zones (`WHERE patient_id = ... AND is_active = true`) — never the
patient's full location history, never another patient's rows.

## Caregiver frontend

- **`frontend/src/components/SafeZoneManager.jsx`** — the zone list
  and create/edit form. Purely presentational: it reports intent
  (start create, start edit, field change, save, deactivate) via
  callback props; `CaregiverTrackingPage.jsx` owns all the actual
  state and fetch calls, exactly like the rest of the page.
- **`frontend/src/components/PatientMap.jsx`** (extended, not
  replaced) — now also renders one read-only circle per active safe
  zone, plus one additional editable marker + circle for whichever
  zone is currently being created/edited. The map now initializes
  either on the patient's location (as before) *or* on an existing
  safe zone's center if the patient has no location yet — a caregiver
  can configure zones before the patient's tracking page has ever been
  used.
- **Center selection** is coordinate-based (typed latitude/longitude
  inputs, always available) and map-based (click anywhere on the map,
  or drag the red draft marker, while a zone is being drafted) — no
  Google Places or Geocoding API is used or enabled. A patient with no
  reported location yet has no map to click on for a brand-new zone in
  this first version; the numeric inputs remain the fallback for that
  specific case, an intentional, documented limitation rather than a
  fabricated default center.
- **Patient switching:** `<PatientMap key={selectedPatientId} ...>`
  (unchanged mechanism from Phase 8) forces a full remount on patient
  change, so a previous patient's circles/draft marker are always
  fully torn down — never left showing on the newly selected patient.
  Safe zones, the draft form, and the geofence status are all
  explicitly reset in the same effect that resets `selectedPatientId`.
- **The caregiver's own browser location is never used** —
  `navigator.geolocation` does not appear anywhere in this phase's
  code. All coordinates the map ever shows come from either the
  Phase 7 latest-location response or the safe-zone API responses.

### Polling

Reuses the existing Phase 7 timer — there is still exactly one
`setInterval`. Each tick now fires two requests instead of one:
`GET .../location/latest` (unchanged, Phase 7) and
`GET .../geofence/status` (new). They answer genuinely different
questions — GPS freshness (`ACTIVE`/`STALE`/`NEVER_REPORTED`) versus
geographic containment (`INSIDE`/`OUTSIDE`/...) — so this isn't
duplicate polling of the same information; it's the same single timer
driving two purpose-built endpoints. Safe zones themselves are loaded
once per patient selection, not on every tick, since they change far
less often than a GPS fix.

The same `activePatientIdRef` stale-response guard from Phase 7
governs both fetches, so a slow-arriving response for a patient the
caregiver has since switched away from can never overwrite the
newly selected patient's location, geofence status, or map.

## Security

- Every safe-zone and geofence endpoint requires the caregiver JWT
  (`get_current_user`) plus an active patient assignment
  (`get_authorized_patient`) — there is no public safe-zone endpoint.
- `get_authorized_safe_zone` additionally checks that a requested
  `safe_zone_id` belongs to the `patient_id` in the URL, closing the
  "right caregiver, wrong patient pairing" gap.
- Unassigned-caregiver and nonexistent-patient requests return the
  identical `404 {"detail": "Patient not found."}` (unassigned/
  nonexistent zone requests return `404 {"detail": "Safe zone not
  found."}`) — no enumeration vector was introduced.
- The patient's tracking credential (Phase 6) cannot authenticate to
  any safe-zone or geofence endpoint — verified directly by test.
- No response from this phase ever includes a tracking token or its
  hash.

## Out of scope (explicitly, this phase)

Not implemented, and not claimed as implemented:

- K-Means, Isolation Forest, or any ML processing.
- Risk scoring of any kind.
- Emergency alerts, SMS, email, or push notifications — an `OUTSIDE`
  result is a technical geographic state only; nothing in this phase
  automatically escalates it.
- Hospital finder, location-history UI, or route history.
- Automatic emergency calling or any medical decision-making.
- Polygon or other non-circular geofences — every zone is a plain
  center point + radius.
