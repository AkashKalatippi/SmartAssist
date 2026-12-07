# Real-Time Tracking (Phase 7)

## Architecture

```
Patient Browser                     Caregiver Browser
  → Browser Geolocation API           → Caregiver login (JWT)
    → TrackingPage.jsx (Phase 6)         → GET /api/patients (Phase 5)
      → tracking credential                → selects a patient
        → POST /api/tracking/location         → GET /api/patients/{id}/location/latest
          → Neon locations table                 → CaregiverTrackingPage.jsx (poll)
```

Phase 6 already built the left-hand side (capture → submit → store).
Phase 7 adds the right-hand side: a caregiver-protected read path from
`locations` back out to a browser, plus enough freshness information
(`ACTIVE` / `STALE` / `NEVER_REPORTED`) to say something useful about
*when* that location was captured, without claiming anything about
the patient's medical condition or safety.

## Two trust boundaries, never crossed

| | Patient (Phase 6) | Caregiver (Phase 7) |
|---|---|---|
| Identity | Tracking credential (`tracking_credentials.token_hash`) | Caregiver JWT (`users` + `patient_caregivers`) |
| Endpoint | `POST /api/tracking/location` | `GET /api/patients/{patient_id}/location/latest` |
| Can write locations? | Yes (that's its only purpose) | **No** — read-only |
| Can read locations? | No | Yes, for assigned patients only |

A caregiver never receives, stores, or sends a patient's tracking
credential — `CaregiverTrackingPage.jsx` only ever holds a JWT (in
`sessionStorage` under `caregiverAuthToken`, a different key from
`TrackingPage.jsx`'s `trackingToken`). Verified directly:
`test_tracking_credential_cannot_authenticate_to_caregiver_endpoint`
confirms a raw tracking token sent as `Authorization: Bearer <token>`
is rejected with 401 by the caregiver endpoint — `get_current_user`
only ever accepts a signed JWT, never a tracking token, because they
are structurally different formats.

## Latest location / tracking status endpoint

`GET /api/patients/{patient_id}/location/latest` — caregiver-protected
(`get_authorized_patient`, the same dependency every other
patient-scoped endpoint uses since Phase 5), read-only.

**Design choice — one combined endpoint, not two:** the phase brief
offered a choice between (A) folding tracking status into the
latest-location response, or (B) a separate
`GET /.../tracking/status` endpoint, with a preference for whichever
"avoids duplicate database queries." This implementation combines
them (option A) in a single `PatientTrackingStatusResponse`, computed
from exactly one query (see below) — a separate endpoint would mean a
second round trip and a second identical `ORDER BY timestamp DESC
LIMIT 1` read for information the first endpoint already has in hand.

**Design choice — 200, not 404, when no location exists yet:** the
brief's plain "latest location" framing suggested returning 404
`"Location not available."` for a patient with no location history.
Because this implementation returns a combined status+location
object instead of a bare location resource, "no location yet" is
recast as `status = NEVER_REPORTED` with `latest_location = null` and
HTTP 200 — a normal, meaningful piece of tracking information for a
caregiver dashboard to render, not an error condition. A caller that
genuinely needs a location resource to exist would still get a clear
signal (`latest_location: null`), just not via an HTTP error code.
This is a considered choice, not an oversight — flagged here in case
it should be revisited.

### Response shape

```json
{
  "patient_id": "...",
  "status": "ACTIVE",
  "latest_location": {
    "location_id": "...",
    "patient_id": "...",
    "latitude": 12.9716,
    "longitude": 77.5946,
    "accuracy": 8.5,
    "altitude": 900.0,
    "speed": 1.2,
    "heading": 45.0,
    "timestamp": "2026-09-27T14:17:31.785710Z"
  },
  "last_seen_at": "2026-09-27T14:17:31.785710Z",
  "location_age_seconds": 3.06
}
```

When no location has ever been recorded: `status = "NEVER_REPORTED"`,
`latest_location = null`, `last_seen_at = null`,
`location_age_seconds = null`.

Nothing about the tracking credential (raw token, hash, or the
`tracking_credentials` row's id) ever appears in this response —
verified by `test_response_never_exposes_token_or_hash`.

### Query

```sql
SELECT * FROM locations
WHERE patient_id = :patient_id
ORDER BY timestamp DESC
LIMIT 1
```

Uses the `(patient_id, timestamp)` composite index from Phase 3
unchanged — no new index, no schema change at all this phase. Reads
exactly one row regardless of how much history a patient has
accumulated (`test_query_returns_only_the_single_latest_record`
inserts 5 locations and confirms the response reflects only the
newest one).

### Authorization / privacy

Identical to every other patient-scoped endpoint since Phase 5: an
unassigned caregiver and a caregiver requesting a nonexistent
`patient_id` both receive the exact same
`404 {"detail": "Patient not found."}` — verified with
`test_nonexistent_and_unassigned_patient_return_identical_response`.
No enumeration vector was introduced by this endpoint.

## Tracking status

Three states — deliberately not four:

| State | Meaning |
|---|---|
| `ACTIVE` | Newest location is `LOCATION_STALE_AFTER_SECONDS` old or less |
| `STALE` | A location exists but is older than that threshold |
| `NEVER_REPORTED` | No location has ever been recorded for this patient |

**Why no `OFFLINE` state:** the brief allowed one, provided it has a
real, distinct definition from `STALE`. No heartbeat or explicit
disconnect signal exists in this system — the only information
available is "how old is the newest stored location." A fourth state
would therefore just be a second arbitrary time threshold with no
actual new information behind it, which is exactly the kind of
invented complexity this phase's own guidance says to avoid. Three
states, one threshold, is the honest reflection of what the system
actually knows.

These are **technical freshness states**, computed purely from
`now() - location.timestamp`. They are not a medical assessment, not a
risk level, and never feed an alert — `STALE` means "the last GPS fix
is old," nothing more. Risk detection and alerts are later phases.

### Freshness threshold

`LOCATION_STALE_AFTER_SECONDS` (`backend/.env`, default `120` — 2
minutes). Configurable, not hard-coded silently; documented in
`backend/.env.example`. 120s gives reasonable slack for
`watchPosition()`'s naturally variable update cadence (Phase 6) without
flip-flopping between `ACTIVE`/`STALE` on every brief gap.

### UTC handling

`app/services/tracking_service._compute_status` computes
`age_seconds = datetime.now(timezone.utc) - location.timestamp`.
`location.timestamp` is read back from a `TIMESTAMP WITH TIME ZONE`
column (Phase 3), which Postgres/asyncpg always returns UTC-aware —
the frontend's clock is never consulted for this calculation, and no
naive datetime is ever compared against an aware one. Boundary
behavior (`age_seconds` just inside/outside the threshold) and correct
UTC arithmetic are both covered directly by tests.

## Caregiver frontend

`frontend/src/CaregiverTrackingPage.jsx` — a new, separate screen from
`TrackingPage.jsx` (which remains the Phase 6 patient page,
unchanged). Reached at `/caregiver`; `TrackingPage.jsx` still owns `/`,
so an existing shared patient tracking link keeps working exactly as
before. No routing library was added — `App.jsx` does a plain
`window.location.pathname` check, since two static screens don't
justify a router dependency yet.

1. **Login:** no caregiver-facing login UI existed before this phase,
   so a minimal email/password form was built here, calling the
   existing `POST /api/auth/login` (Phase 4) — no new authentication
   mechanism. The JWT is stored in `sessionStorage` under
   `caregiverAuthToken`, separate from `TrackingPage.jsx`'s
   `trackingToken` key.
2. **Patient selection:** `GET /api/patients` (Phase 5, unchanged) —
   no new patient-list endpoint. A single authorized patient is
   auto-selected; multiple show a `<select>`. Only patients the
   caregiver is actually assigned to can ever appear, because that's
   all the endpoint ever returns.
3. **Polling:** fetches `GET /api/patients/{id}/location/latest`
   immediately on selection, then every
   `VITE_TRACKING_REFRESH_INTERVAL_MS` (default `7000`, i.e. 7
   seconds — within the suggested 5-10s range). This is HTTP polling,
   not a push channel: no WebSocket, no Server-Sent Events, no Redis,
   no background worker. A small on-page hint states this explicitly
   ("via periodic refresh, not instant push") so the UI doesn't
   overclaim real-time delivery.
4. **Cleanup / race safety:** the polling `useEffect` clears its
   `setInterval` whenever the selected patient changes or the
   component unmounts, so no orphaned timer keeps running.
   `isFetchingRef` skips starting a new request while one is still in
   flight (no overlapping requests); `activePatientIdRef` discards any
   response that arrives after the caregiver has since switched to a
   different patient, preventing a stale response from overwriting a
   newer selection.
5. **Errors:** a `401` clears the stored JWT and returns to the login
   form; a `403`/`404` shows "This patient is not accessible."; a
   network failure shows a distinct message — none of these expose
   raw error bodies, stack traces, or internal details.

## What this phase deliberately does not do

- No Google Maps, no markers, no map rendering — location is shown as
  plain latitude/longitude/accuracy/altitude/speed/heading text.
- No geocoding (coordinates are never converted to an address).
- No location history screen, chart, route line, or movement trail —
  only the single latest location. History is a later phase.
- No geofencing, safe-zone membership, or boundary-crossing logic.
- No K-Means, Isolation Forest, or any ML processing.
- No alerts, emergency events, SMS, or email — a `STALE` or
  `NEVER_REPORTED` status is a technical state only, never
  automatically escalated.
- No WebSockets, Server-Sent Events, Redis, or background workers —
  simple HTTP polling, honestly described as such.
