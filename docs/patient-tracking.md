# Patient GPS Tracking (Phase 6)

## Architecture

```
Patient mobile browser
  → Browser Geolocation API
    → Patient tracking page (frontend/src/TrackingPage.jsx)
      → Tracking credential (not a caregiver JWT)
        → POST /api/tracking/location
          → Validation (schemas/tracking.py)
            → Neon locations table
```

This phase implements exactly this chain: GPS capture → secure
submission → validation → storage. It does not build the caregiver
map/dashboard, Google Maps, geofencing, ML, or alerts — those are
later phases and consume the location rows this phase writes.

## Why not just accept `patient_id` + coordinates?

Because `patient_id` is not a secret — a caregiver already sees it in
every patient API response. An endpoint that trusted a bare
`patient_id` would let anyone who ever saw that id (or guessed a UUID,
however unlikely) write fake locations for that patient. The patient
also can't be given a normal caregiver JWT: patients don't have `users`
rows, passwords, or logins (see `docs/authentication.md`), and reusing
the caregiver auth system for patients would blur a distinction this
project has kept deliberately sharp since Phase 4.

The solution is a **new, minimal table**: `tracking_credentials`,
holding a credential whose only purpose is "may submit GPS locations
for this one patient." It is not the `patients` table, is not the
caregiver JWT system, and grants no other permission.

## `tracking_credentials`

| Column | Purpose |
|---|---|
| `id` | UUID PK |
| `patient_id` | FK → `patients.id`, `ON DELETE RESTRICT` |
| `token_hash` | SHA-256 hex digest of the raw token — never the raw token itself |
| `is_active` | `false` once revoked or superseded |
| `created_at` | when issued |
| `revoked_at` | when revoked/superseded (nullable) |
| `last_used_at` | updated on every accepted submission |

A partial unique index, `uq_tracking_credentials_active_patient
(patient_id) WHERE is_active = true`, enforces **one active credential
per patient** at the database level, not just in application code.

### Token generation and hashing

`app/services/security.py`:

- `generate_tracking_token()` — `secrets.token_urlsafe(32)`: 256 bits
  of cryptographically secure randomness, not derived from the
  patient's id or any other predictable value.
- `hash_tracking_token(raw_token)` — SHA-256, **not** Argon2.

This is a deliberate contrast with password hashing. Argon2 (used for
caregiver passwords) is a *slow* hash, designed to make brute-forcing
a low-entropy, human-chosen password expensive. A tracking token is
the opposite: a 256-bit random value with no brute-forceable
structure at all — slowing down its hash would only make every GPS
submission needlessly expensive without adding real security. A fast
hash plus an exact-match database lookup is the standard, correct
choice for high-entropy API-key-style credentials.

The raw token is generated only in memory, returned once in the
`POST /api/patients/{id}/tracking` response, and never persisted —
only its hash is stored. It is never logged (nothing in this codebase
logs request/response bodies).

### One active credential, no automatic expiration

Two design questions this phase had to settle, both resolved toward
the simpler option per the phase's own guidance:

- **One active credential vs. several concurrent ones per patient:**
  one. Issuing a new credential (`POST .../tracking`) atomically
  revokes any existing active one first — a caregiver never has to
  separately track and revoke old credentials by id.
- **Automatic expiration vs. explicit revocation only:** explicit
  revocation only, no `expires_at`. A short, arbitrary expiry would
  make real unattended patient tracking unreliable (the tracking page
  has no way to silently "renew" a token); a caregiver-driven
  `DELETE /api/patients/{id}/tracking` is the only way a credential
  stops working, aside from being superseded by a new one. This
  trade-off — documented here rather than left implicit — can be
  revisited if a future phase needs it.

## Caregiver-protected endpoints (`app/api/patients.py`)

| Method | Path | Effect |
|---|---|---|
| POST | `/api/patients/{patient_id}/tracking` | Revokes any existing active credential, issues a new one, returns the raw token **once** |
| DELETE | `/api/patients/{patient_id}/tracking` | Revokes the active credential; 404 if none exists |

Both reuse `get_authorized_patient` (Phase 5) exactly like every other
patient-scoped endpoint: `current_user.role == "CAREGIVER"` is never
sufficient by itself — the caller must have an active
`patient_caregivers` assignment to this specific patient, and an
unassigned caregiver gets the same `404 Patient not found` as a
nonexistent patient id (no enumeration leak).

Revocation is soft: it flips `is_active` on the credential row. It
never touches `locations` — historical GPS history collected under a
now-revoked credential remains exactly as it was.

## Patient-facing endpoint (`app/api/tracking.py`)

`POST /api/tracking/location` — deliberately its own router, tagged
separately in OpenAPI (`patient-tracking` vs. `patients`), and
requiring **no JWT and no `get_current_user` at all**. Identity here
comes entirely from `tracking_token` in the request body.

Request body (`LocationSubmission`):

| Field | Required | Notes |
|---|---|---|
| `tracking_token` | yes | resolved to a patient; see below |
| `latitude` | yes | -90..90, rejects NaN/±Infinity |
| `longitude` | yes | -180..180, rejects NaN/±Infinity |
| `accuracy` | no | meters, must be ≥ 0 |
| `altitude` | no | meters |
| `speed` | no | must be ≥ 0 — stored as reported, never treated as medically meaningful |
| `heading` | no | 0..360 degrees |
| `timestamp` | yes | must be timezone-aware; normalized to UTC on write |

There is **no `patient_id` field** — the schema uses `extra="forbid"`,
so a client attempt to include one is rejected outright (422) rather
than silently ignored. `app/services/tracking_service.submit_location`
resolves the patient purely by hashing `tracking_token` and looking up
an active `tracking_credentials` row; there is nothing else in the
request for a malicious client to spoof.

Response is deliberately minimal: `{"status": "recorded"}`. Nothing
about the patient is echoed back.

### Timestamp handling

- Rejects naive (timezone-less) timestamps outright.
- Normalizes any valid timezone-aware timestamp to UTC before storage.
- Rejects a timestamp further in the future than
  `LOCATION_MAX_FUTURE_SKEW_SECONDS` (default 300s / 5 minutes,
  configurable via `backend/.env`) — this accounts for ordinary clock
  drift between a patient's device and the server, not a security
  control. There is no lower bound: a location submitted with an
  older timestamp (e.g. a reading queued while offline and sent late)
  is accepted, consistent with `Location.timestamp`'s original design
  intent (Phase 3) of representing when the GPS fix was captured, not
  necessarily when the row was inserted.

## Authorization summary

```
JWT → authenticated caregiver → patient_caregivers → create/revoke credential
tracking_token → tracking_credentials (active only) → patient_id → location write
```

These are two entirely separate authorization paths that never cross:
a caregiver JWT cannot submit a location (the tracking endpoint
ignores the `Authorization` header entirely), and a tracking token
cannot perform any caregiver operation (it isn't a JWT and isn't
accepted by `get_current_user`).

## Frontend: the patient tracking page

`frontend/src/TrackingPage.jsx` — currently the app's only screen (the
caregiver dashboard doesn't exist yet; `App.jsx` renders this page
directly, with client-side routing deferred to that later phase).

- Reads a `?token=` query parameter on load, if present; otherwise
  falls back to a manually-entered code, or a previously-stored one.
- Stores the token in `sessionStorage` (tab-scoped, cleared when the
  tab closes) rather than `localStorage` — long enough to survive a
  page refresh during a tracking session, without persisting a
  sensitive credential indefinitely on what may be a shared device.
- Strips `?token=` from the visible URL via `history.replaceState`
  immediately after reading it, reducing on-screen exposure. This is
  a partial mitigation, not a complete one: the token can still remain
  in the browser's history entries for the original URL. A future
  phase distributing tracking links should weigh a short-lived,
  one-time-use link or an out-of-band delivery mechanism instead —
  this trade-off is deliberately left open here, not silently assumed
  solved.
- Uses `navigator.geolocation.watchPosition` (not manual polling) so
  the browser — not an arbitrary interval this app invents — decides
  when a meaningful position update exists; a lightweight
  signature check (lat, lng, device timestamp) skips re-sending an
  exactly identical observation.
- Handles `PERMISSION_DENIED`, `POSITION_UNAVAILABLE`, and `TIMEOUT`
  distinctly, and a fetch failure/non-OK response, each with its own
  status/message.
- Shows a simple client-side status (`active` / `delayed` / `offline`
  / `error`) — `delayed` is purely "no successful submission in the
  last 60 seconds"; this is not the caregiver dashboard's eventual
  Tracking Active / Delayed / Offline logic (a later phase), just
  enough of a foundation (`tracking_credentials.last_used_at`, plus
  this client-side timer) for that phase to build on.
- Reads the backend's address from `VITE_API_BASE_URL`
  (`frontend/.env`, git-ignored; `.env.example` documents the
  placeholder) rather than a hard-coded URL — Vite only exposes
  `VITE_`-prefixed variables to the browser, so this is structurally
  incapable of leaking a non-public secret even if one were mistakenly
  added to the same file.

No Google Maps, no map rendering, no dashboard — this page's only job
is capture → submit → show status.

## What this phase deliberately does not do

- No geofencing, K-Means, Isolation Forest, risk detection, or alert
  generation — a location submission only ever writes a row to
  `locations`.
- No location-history or current-location read APIs for caregivers —
  those are later phases; this phase is write-only from the patient
  side.
- No rate-limiting middleware or external infrastructure — the
  submission payload is already small and fully bounded by its schema
  (a handful of scalar fields, `extra="forbid"`, a capped
  `tracking_token` length), which is the "reasonable request
  validation" this phase calls for without introducing new
  infrastructure.
