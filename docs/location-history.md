# Location History (Phase 10)

## Architecture

```
Caregiver Browser
  → caregiver JWT (Phase 4)
    → selects a patient (Phase 5)
      → GET /api/patients/{id}/locations?limit&offset&start_time&end_time
        → Neon locations table (Phase 3, unchanged schema)
          → LocationHistoryPanel.jsx (manual refresh / filter / page)
```

Phase 7 built a single read path from `locations`: the *latest*
location only. Phase 10 adds a second, independent read path over the
same table — the full, paginated, time-filterable history — without
touching Phase 7's endpoint, schema, or response shape. Both endpoints
answer different questions (freshness vs. history) and neither is
built in terms of the other.

## The `locations` table needed no changes

Before writing any code, the existing table (Phase 3, still as
Phase 6 left it) was inspected directly: `id`, `patient_id`,
`latitude`/`longitude`, `accuracy`/`altitude`/`speed`/`heading`
(nullable), `timestamp` (`TIMESTAMP WITH TIME ZONE`, not null), and —
critically — the composite index `ix_locations_patient_timestamp` on
`(patient_id, timestamp)` already created in Phase 3. That index is
exactly what a "history for one patient, newest first, optionally
bounded by a time range" query needs. No migration was written for
this phase; no duplicate history table was created.

## Endpoint

`GET /api/patients/{patient_id}/locations` — caregiver-protected
(`get_authorized_patient`, the same dependency Phases 5/7/9 use),
strictly read-only. A patient's tracking credential (Phase 6) cannot
authenticate here — it isn't a JWT, and this endpoint (like every
other patient-scoped endpoint) only accepts one.

### Query parameters

| Parameter | Default | Bounds | Notes |
|---|---|---|---|
| `limit` | `LOCATION_HISTORY_DEFAULT_LIMIT` (100) | `1..LOCATION_HISTORY_MAX_LIMIT` (500) | Rejected with 422 outside range |
| `offset` | `0` | `>= 0` | Rejected with 422 if negative |
| `start_time` | none | must be timezone-aware | Naive timestamp → 422 |
| `end_time` | none | must be timezone-aware | Naive timestamp → 422 |

Both bounds are configurable via `backend/.env`
(`LOCATION_HISTORY_DEFAULT_LIMIT`, `LOCATION_HISTORY_MAX_LIMIT`) —
not hard-coded — so they can be tuned without a code change.
`start_time > end_time` is rejected with
`422 {"detail": "start_time must not be after end_time."}` before any
query runs.

### Response shape

```json
{
  "items": [
    {
      "location_id": "...",
      "patient_id": "...",
      "latitude": 12.9716,
      "longitude": 77.5946,
      "accuracy": 8.5,
      "altitude": 900.0,
      "speed": 1.2,
      "heading": 45.0,
      "timestamp": "2026-09-27T14:17:31.785710Z"
    }
  ],
  "limit": 100,
  "offset": 0,
  "returned_count": 1,
  "has_more": false
}
```

Each item reuses `LatestLocationInfo` (Phase 7) unchanged, rather than
a second, near-identical schema — a history record and a "latest
location" record are the same shape, and the project's existing
`location_id` aliasing convention (`Field(validation_alias="id")`)
already applies.

Ordering is always `timestamp DESC` (newest first) — deterministic,
and matching how the existing `(patient_id, timestamp)` index is
naturally read. A caregiver UI wanting oldest-first display reverses
the list client-side; the API's ordering never changes based on
presentation preference.

An empty result (a patient with no location history, or none in the
requested time window) is a normal `200` with `items: []` — never a
`404`. A patient may legitimately have no history yet, and an empty
list is not an error.

### `has_more` without a COUNT query

The service queries `limit + 1` rows and returns only `limit` of them;
`has_more = len(rows) > limit`. This avoids a second, more expensive
`COUNT(*)` scan purely to answer "is there another page" — information
the `limit + 1` trick already gives for free.

### Query executed

```sql
SELECT * FROM locations
WHERE patient_id = :patient_id
  [AND timestamp >= :start_time]
  [AND timestamp <= :end_time]
ORDER BY timestamp DESC
LIMIT :limit + 1
OFFSET :offset
```

All filtering, ordering, and pagination happen at the database level
— a patient's full history is never loaded into Python memory to be
sliced or filtered there, regardless of how many GPS observations have
accumulated.

### Authorization / privacy

Identical to every other patient-scoped endpoint since Phase 5: an
unassigned caregiver and a caregiver requesting a nonexistent
`patient_id` both receive the exact same
`404 {"detail": "Patient not found."}` — no enumeration vector.
Unauthenticated requests receive `401`. A patient's tracking
credential, sent as a bearer token, also receives `401` — it is
structurally rejected by `get_current_user` before authorization is
even evaluated. Nothing about the tracking credential (raw token,
hash, or id) ever appears in a history response.

### Read-only guarantee

This endpoint only ever executes a `SELECT`. There is no code path in
`app/services/location_history_service.py` or
`app/api/location_history.py` capable of inserting, updating, or
deleting a `locations` row — verified directly by calling the endpoint
twice in a row and confirming byte-identical responses.

## Caregiver frontend

`frontend/src/components/LocationHistoryPanel.jsx` — a new
presentational section rendered inside `CaregiverTrackingPage.jsx`,
alongside (not replacing) the existing map, live status, and
safe-zone sections. Follows the same split as `SafeZoneManager.jsx`:
the panel only renders UI and reports intent via callback props; all
fetching and state live in the page component.

1. **Table:** Timestamp, Latitude, Longitude, Accuracy, Speed,
   Heading, Altitude. A `null` optional field renders as `—`, never a
   fabricated `0` or a blank cell that could be misread as "not yet
   loaded."
2. **Time-range filter:** two browser-native `<input type="datetime-local">`
   fields ("From"/"To"), converted to ISO 8601 via `new Date(value).toISOString()`
   before being sent as `start_time`/`end_time`. A client-side check
   rejects an inverted range before the request is even sent (the
   backend's own 422 remains the authoritative check).
3. **Pagination:** explicit Previous/Next buttons that replace the
   currently displayed page (never infinite-accumulation). `limit` is
   always sent explicitly as `HISTORY_PAGE_SIZE` (50) — never left to
   the backend's own default — so the page's own offset arithmetic
   always matches what was actually requested. `Next` is disabled when
   `has_more` is `false`; `Previous` is disabled at `offset === 0`.
4. **No new polling loop:** every history fetch is triggered by an
   explicit action — selecting a patient, clicking Apply, Refresh,
   Previous, or Next. It is never added to the existing
   `REFRESH_INTERVAL_MS` timer from Phase 7/9, and does not extend or
   share that timer's fetch call.
5. **Patient-switching safety:** switching patients resets the
   history table, filters, and pagination immediately. Because history
   requests are manual rather than polled, `activePatientIdRef` alone
   isn't sufficient to catch every stale response — two manual
   requests for the *same* patient can also race (e.g. a fast
   double-click on Next). A monotonically increasing
   `historyRequestIdRef` is checked alongside `activePatientIdRef` on
   every response, so only the most recent request for the currently
   selected patient is ever applied to the UI.
6. **No history map:** the phase brief explicitly permitted skipping a
   path-drawing map ("a history-point map is sufficient... do not add
   unnecessary complexity"). This implementation skips the map
   entirely — the existing `PatientMap.jsx` and live tracking view are
   completely unchanged by this phase. A tabular view already presents
   every field precisely (including nullable ones), and the phase adds
   no plotting logic that would need its own testing and maintenance.

## What this phase deliberately does not do

- No new or duplicate history table, and no schema migration — the
  Phase 3 `locations` table and its existing index are unchanged and
  sufficient.
- No ML, risk scoring, anomaly detection, or alerts of any kind.
- No hospital-finder or geofence-history recalculation.
- No editing or deleting of location records — this endpoint is
  strictly read-only.
- No history path/route line drawn on a map (see above) — a tabular
  view only.
- No second polling loop — every history fetch is a manual, explicit
  action.
