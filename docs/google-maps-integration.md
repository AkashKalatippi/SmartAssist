# Google Maps Integration (Phase 8)

## Purpose

Google Maps visualizes the latest caregiver-authorized patient
location on the existing caregiver tracking page. It is a
**visualization layer only** — it never determines, stores, or
verifies a location itself.

## Data flow

```
Patient GPS (Phase 6)
  → FastAPI → Neon locations table (Phase 3/6)
    → GET /api/patients/{id}/location/latest (Phase 7, unchanged)
      → CaregiverTrackingPage.jsx (Phase 7 polling, unchanged)
        → PatientMap.jsx
          → Google Maps JavaScript API → patient marker
```

The authoritative location remains Neon PostgreSQL via FastAPI.
Google Maps is never the source of truth: if it fails to load, the
plain-text location details (unchanged since Phase 7) still show the
same coordinates from the same API response — the two are independent
siblings, not a chain where one depends on the other succeeding.

No backend code changed in this phase (verified: `git status` shows
only `frontend/` changes). No new backend endpoint was created for
Google Maps — the browser talks to the Google Maps JavaScript API
directly, and to FastAPI only through the existing Phase 7 endpoint.

## Library choice

`@googlemaps/js-api-loader` (Google's official, framework-agnostic
loader) — not a third-party React wrapper. Given this project's React
version (19.2.8, still very new as of this writing), avoiding a
React-specific Google Maps wrapper sidesteps any peer-dependency or
untested-compatibility risk entirely; the loader has zero peer
dependencies and is used the same way regardless of framework. Our
own `PatientMap.jsx` wraps the vanilla `google.maps.Map` and
`google.maps.Marker` (the classic marker, not `AdvancedMarkerElement` —
the newer advanced-marker API requires a Map ID to be configured in
Google Cloud Console first, an extra setup step not needed for this
phase's scope; classic `Marker` remains fully supported).

## API key

- **Variable:** `VITE_GOOGLE_MAPS_API_KEY` (`frontend/.env`,
  git-ignored; `frontend/.env.example` documents the placeholder).
  Vite only exposes `VITE_`-prefixed variables to the browser — this
  is intentional and expected for a Maps *browser* key, and is exactly
  why no backend secret (`DATABASE_URL`, `JWT_SECRET_KEY`, tracking
  credentials) may ever be given a `VITE_` name.
- **Missing key:** handled gracefully. `PatientMap` renders "Google
  Maps is not configured." instead of attempting to load anything —
  it never throws, and the production build succeeds with or without
  the variable set (verified: `npm run build` succeeds with no
  `VITE_GOOGLE_MAPS_API_KEY` in the environment at all).
- **Real key:** never committed. Confirmed via `git status`/`git diff`
  review and a `git check-ignore -v frontend/.env`.

### Google Cloud setup (for whoever configures a real key)

1. Create or select a Google Cloud project.
2. Enable **Maps JavaScript API** only — do not enable Places,
   Directions, Routes, or Geocoding; none of them are used by this
   phase, and enabling unused APIs is unnecessary attack surface and
   unnecessary billing exposure.
3. Create a browser API key (APIs & Services → Credentials → Create
   Credentials → API key).
4. **Application restriction:** HTTP referrers (websites). Add the
   local development origin this project actually uses —
   `http://localhost:5173/*` (Vite's default dev server port; see
   `frontend/vite.config.js` — nothing in this project hard-codes a
   different port) — plus whatever origin(s) a real deployment uses.
5. **API restriction:** restrict the key to **Maps JavaScript API**
   only.
6. Put the key in `frontend/.env` as `VITE_GOOGLE_MAPS_API_KEY=...`.
   Never commit this file (already git-ignored; verified).

## Map behavior

- **One marker.** Exactly one `google.maps.Marker` exists per selected
  patient at a time.
- **Initial centering.** The map is created and centered on the
  patient's coordinates the first time they become available for a
  given `PatientMap` instance. It is never initialized with a
  placeholder/default coordinate — if there is no location yet
  (`NEVER_REPORTED`), the map isn't created at all; a text message is
  shown instead ("No location data available yet.").
- **Marker updates.** A later poll response with new coordinates moves
  the existing marker (`marker.setPosition(...)`) — it never creates a
  second marker.
- **No forced recentering.** After the initial fix, the map's center
  is never changed again by this component, even as the marker moves —
  a caregiver who has manually panned/zoomed is never fought by the
  interface on every ~7s poll tick.
- **STALE.** The marker is not removed or hidden when status becomes
  `STALE` — the map keeps showing the last known position. The `STALE`
  label itself is carried entirely by the existing Location Details
  panel (unchanged since Phase 7), which sits directly beside the map;
  `PatientMap` was deliberately not given a `status` prop or its own
  stale-specific styling, to avoid duplicating a distinction the
  adjacent text already makes clearly.
- **NEVER_REPORTED.** No marker, no map initialization, no fake/default
  coordinates — just the "No location data available yet." message.
- **No patient selected at all.** A separate top-level message ("Select
  a patient to view their location.") is shown above the map/details
  layout, which itself doesn't render until a patient is selected.
- **Patient switching.** `CaregiverTrackingPage` renders
  `<PatientMap key={selectedPatientId} .../>` — changing the key forces
  React to fully unmount the previous `PatientMap` instance (running
  its cleanup, which detaches its marker) and mount a completely fresh
  one for the new patient. There is no code path where a previous
  patient's marker can persist onto a new patient's map.
- **Controls.** Deliberately minimal: `streetViewControl: false`,
  `mapTypeControl: false` (no satellite/terrain toggle), `zoomControl:
  true`, `fullscreenControl: true`. No drawing tools, place search,
  traffic/transit layers — none of that is needed for viewing one
  point.
- **Zoom.** Default `16` — close enough to see a patient's immediate
  surroundings clearly without being so tight that ordinary GPS jitter
  reads as large movement. Not derived from any specific geography;
  chosen as a reasonable general-purpose default.
- **Accuracy.** Displayed as text in the existing Location Details
  list (unchanged since Phase 6/7). No accuracy circle was added on
  the map — the phase brief explicitly allowed skipping this if it
  would add unnecessary complexity, and a single-patient view doesn't
  need it to be useful.
- **Marker title.** `"Patient location"` — no patient name, phone
  number, or medical information in the marker itself.

## Polling

Reuses the exact Phase 7 polling loop — there is no second polling
loop, no second network request pattern for the map. Every latest-
location response is stored once in `CaregiverTrackingPage`'s
`trackingStatus` state and fans out to two independent renders:

```
poll → trackingStatus state
         ├─→ Location Details text (unchanged since Phase 7)
         └─→ <PatientMap latitude={...} longitude={...} /> (new)
```

The Phase 7 stale-response guard (`activePatientIdRef`, discarding a
response for a patient that's no longer selected) is untouched and
still governs what reaches `trackingStatus` — `PatientMap` only ever
sees whatever `trackingStatus` currently holds, so it inherits that
protection for free rather than needing its own copy.

## Security

- The caregiver JWT is used exactly as in Phase 7 (`Authorization:
  Bearer <token>` to FastAPI). It is never passed to Google Maps in
  any form.
- The patient's tracking credential (Phase 6) is never sent to, or
  visible from, the caregiver page at all — `CaregiverTrackingPage`
  has never held a tracking credential in any phase.
- `PatientMap` receives only two numbers (`latitude`, `longitude`) and
  a browser-safe Maps key — nothing else from the backend response
  reaches it.
- A caregiver who isn't authorized for a patient never reaches this
  code path in the first place: `GET /api/patients/{id}/location/latest`
  still enforces the Phase 5/7 authorization (`get_authorized_patient`)
  before any coordinate is returned; the map cannot bypass that check
  because it never talks to the backend itself.
- If Google Maps fails to load (bad/missing key, network block), the
  failure is contained to `PatientMap`'s own status message — it does
  not hide, replace, or fall back to any other source for the location
  text, and it never falls back to an unauthorized behavior of any
  kind.

## Testing

- `frontend/src/components/PatientMap.test.jsx` — the Google Maps
  loader and `google.maps.Marker` are fully mocked (fake `Map`/`Marker`
  classes recording their own calls); no real network access, no real
  API key, no real Google Cloud dependency. Covers: missing key,
  missing coordinates, initial centering, marker move-not-recreate, no
  recenter on update, stale-marker persistence, unmount cleanup, and a
  controlled (non-leaking) load-failure message.
- `frontend/src/CaregiverTrackingPage.test.jsx` — `PatientMap` itself
  is replaced with a minimal stub (exposing its received props via
  `data-*` attributes) so these tests verify *integration*
  (CaregiverTrackingPage passes the right coordinates, resets them
  immediately on patient switch before a slow response can leak
  through) without re-mocking the Google Maps loader a second time.
- Backend: unchanged and re-run in full as regression (Phase 2–7
  suite) — no backend test file needed touching for this phase.

## What this phase deliberately does not do

Not implemented, and not claimed as implemented:

- Geofencing, safe zones, or any boundary/inside-outside calculation.
- K-Means, Isolation Forest, or any ML processing.
- Emergency alerts, notifications (SMS/email/push) of any kind.
- Reverse geocoding (no address/city/landmark lookup) — coordinates
  are shown as coordinates.
- Google Places (no autocomplete, nearby search, hospitals) — Hospital
  Finder is a later phase.
- Directions/routes/ETA.
- Location history — no previous points, polylines, trails, or
  breadcrumbs; only the single latest position is ever shown.

## A note on precision

The map shows the latest **stored GPS observation**, not a live,
continuously-updated position, and not a medically precise location.
GPS accuracy is device- and environment-dependent (already true since
Phase 6) — the accuracy value is displayed as reported, never
interpreted as a guarantee.
