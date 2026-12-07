# Map Provider Architecture & Leaflet OpenStreetMap Integration

## Overview
The application provides interactive spatial tracking and geofence visualization using **Leaflet** and **OpenStreetMap (OSM)** tiles by default.

---

## Architectural Decision: OSM Default, Google Maps Optional

1. **Zero Key Dependency & Always Operational**:
   - The original application relied entirely on Google Maps. If `VITE_GOOGLE_MAPS_API_KEY` was missing, invalid, or quota-limited, the UI rendered a dead screen stating *"Google Maps is not configured"*.
   - In accordance with Phase P1, the primary map provider across the Caregiver Dashboard (`/dashboard`) and Patient Portal (`/patient/home`) is Leaflet with OpenStreetMap tiles.
   - OSM requires no API keys, billing setup, or remote quota tokens, guaranteeing that the map renders reliably out of the box in every deployment and test environment.

2. **OpenStreetMap Attribution**:
   - All OSM layers include attribution compliant with OpenStreetMap licensing:  
     `© OpenStreetMap contributors` linking to `https://www.openstreetmap.org/copyright`.

3. **Optional Google Maps Provider**:
   - If a valid `VITE_GOOGLE_MAPS_API_KEY` is provided, the legacy `PatientMap` component remains available.
   - If Google Maps fails or is not configured, the app silently falls back to Leaflet + OSM without broken UI states.

4. **Address Search via Nominatim**:
   - In the "Add Patient" modal, caregivers can search street addresses or landmarks.
   - Nominatim (`https://nominatim.openstreetmap.org/search`) is debounced (1 req/s maximum per OSM usage policy) with explicit user-agent headers.
   - If Nominatim is unavailable or times out, the map-click placement mechanism remains functional as a reliable fallback.

---

## Technical Solutions in LiveMap Component

The reusable `LiveMap.jsx` (`frontend/src/components/LiveMap.jsx`) addresses several common Leaflet integration issues:

- **Vite Bundler Marker Asset Resolution**:
  Standard Leaflet stylesheets attempt to load marker icons via relative paths that break under Vite's hashed asset pipeline. `LiveMap.jsx` imports `marker-icon-2x.png`, `marker-icon.png`, and `marker-shadow.png` directly and binds them using `L.icon()`.

- **Dynamic Container Sizing (`invalidateSize`)**:
  Tab changes and responsive viewport shifts often cause Leaflet maps to render gray or misaligned tiles. `LiveMap.jsx` observes container dimensions using a guarded `ResizeObserver` and invokes `map.invalidateSize()` automatically.

- **Multi-Patient Telemetry Markers**:
  The caregiver map plots all assigned patients simultaneously:
  - **Green marker**: Patient is inside designated safe zone.
  - **Red / Pulsing marker**: Patient is outside designated safe zone or high risk.
  - **Amber marker**: Location data is stale (> 120s).
  - **Gray marker**: No location reported yet.

- **In-Place Updates without Remount Flicker**:
  Marker coordinates, circle radiuses, and breadcrumb polylines update imperatively without destroying or remounting the underlying map instance.
