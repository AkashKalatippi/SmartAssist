# Smart Lost-Person Assistance System for Alzheimer's Patients

[![Stack](https://img.shields.io/badge/Stack-FastAPI%20%7C%20React%2019%20%7C%20PostgreSQL-teal.svg)](#tech-stack)
[![Testing](https://img.shields.io/badge/Testing-pytest%20%7C%20Vitest-emerald.svg)](#testing--verification)
[![License](https://img.shields.io/badge/License-Academic%20MCA-slate.svg)](#)

A full-stack, real-time safety monitoring, geofencing, and movement-pattern anomaly detection platform for Alzheimer's patients and their caregivers. Built with a production-grade FastAPI asynchronous backend, managed Neon PostgreSQL database, scikit-learn machine learning engine, and a React 19 / Tailwind 4 / Leaflet frontend.

---

## ⚠️ Important Mandatory Disclaimers

> [!CAUTION]
> ### TECHNICAL MONITORING ONLY — NOT A MEDICAL DIAGNOSIS OR CLINICAL TOOL
> **SmartAssist is a technical location monitoring and caregiver assistance tool. It is NOT a medical device, clinical diagnostic instrument, or clinical decision-support system. It NEVER provides medical diagnosis, cognitive assessment, or treatment plans for Alzheimer's disease, dementia, or any health condition.**

> [!WARNING]
> ### NOT AN EMERGENCY DISPATCH SERVICE
> **SmartAssist does NOT contact, notify, or dispatch emergency services (such as 911, 112, 999, ambulance, police, or medical responders). In a life-threatening crisis or emergency, caregivers must immediately dial local emergency dispatch services directly.**

- **Medication Reminders:** All medication features serve strictly as scheduling reminder aids. SmartAssist **never** provides medical advice, dosage calculations, or drug interaction checks. Caregivers must consult licensed physicians or pharmacists.
- **Sensor & Telemetry Limitations:** GPS, battery, and network telemetry depend on client hardware, satellite reception, and cellular connectivity. Maps serve as visual aids; coordinates in Neon PostgreSQL represent the authoritative historical log.
- **Device Battery Readings:** Battery level is detected via the W3C Battery Status API where supported (Chromium browsers). Unsupported environments (iOS, desktop Firefox) show an honest "Not available" state without fabrications.

---

## Architecture

```mermaid
flowchart TD
    subgraph Clients["Frontend Clients (React 19 + Vite + Tailwind 4)"]
        CG["Caregiver Dashboard (/caregiver)<br/>• Live Multi-Patient Map (Leaflet)<br/>• Risk & Kinematics Gauge<br/>• Medication Adherence & Wizard<br/>• SOS Emergency Siren Banner<br/>• Voice Notes & Message Thread<br/>• Audit Logs & Hospital Finder"]
        PT["Patient Portal (/patient/home)<br/>• Accessible High-Contrast Interface<br/>• Full-Screen Audio Alarm Overlay<br/>• 10s Cancel SOS Distress Button<br/>• One-Tap 'Talk to Caretaker'<br/>• Battery & Keepalive Telemetry"]
    end

    subgraph API["FastAPI Backend (Async Architecture)"]
        AUTH["Auth & Role Guard<br/>• Argon2 Hashing & JWT<br/>• Strict CAREGIVER vs PATIENT isolation"]
        ROUTER["API Gateways<br/>• /api/patients & /api/safe-zones<br/>• /api/tracking & /api/locations<br/>• /api/medications & /api/sos<br/>• /api/voice-messages & /api/hospitals"]
        SCHED["Lifespan Scheduler Worker<br/>• Materializes medication doses<br/>• Evaluates missed doses & stale updates"]
    end

    subgraph Intelligence["ML & Analytics Engine (scikit-learn)"]
        ML_PRE["Equirectangular Projection & Kinematics<br/>• GPS spike & glitch teleport filter<br/>• Speed & transport-mode classifier"]
        KMEANS["Metric Stay-Point K-Means<br/>• Silhouette score automated k (2-8)<br/>• Habituation centroids & p95 radii"]
        IFOREST["Calibrated Isolation Forest<br/>• Contamination 0.1, 200 estimators<br/>• k-of-n windowed noise suppression"]
        RISK["Deterministic Risk Engine<br/>• Geofence + Anomaly + Speed + Staleness"]
    end

    subgraph Storage["Authoritative Storage & External Services"]
        NEON[("Managed Neon PostgreSQL<br/>• SQLAlchemy 2.0 Async + asyncpg<br/>• Alembic database schema migrations<br/>• Voice message bytea storage")]
        OSM["OpenStreetMap / Overpass API<br/>• Nearby emergency clinics & hospitals<br/>• Dynamic radius expansion (5km-30km)"]
    end

    CG <-->|"REST API + Polling"| ROUTER
    PT <-->|"Tracking Token + Voice/SOS"| ROUTER
    ROUTER <--> AUTH
    ROUTER <--> NEON
    ROUTER <--> Intelligence
    SCHED <--> NEON
    ROUTER <--> OSM
```

---

## Tech Stack

| Domain | Technologies |
| :--- | :--- |
| **Frontend (Web & Mobile)** | React 19, Vite, Tailwind CSS 4, Framer Motion, Lucide Icons, Leaflet / OpenStreetMap |
| **Mobile Native (Android)** | Capacitor 8, Android SDK (API 34/35), Keystore Secure Storage, Local Notifications, Haptics |
| **Backend** | FastAPI, Starlette, Python 3.11+, Pydantic v2, Uvicorn |
| **Database & ORM** | Neon Serverless PostgreSQL, SQLAlchemy 2.0 (async), asyncpg, Alembic |
| **Machine Learning** | scikit-learn, pandas, numpy, joblib (K-Means, Isolation Forest, Equirectangular) |
| **Security & Auth** | Argon2 password hashing, PyJWT, Tracking Token SHA-256 validation |
| **Testing** | pytest, pytest-asyncio (real Neon integration tests), Vitest, Testing Library |

---

## Quick Start & Setup

### Prerequisites
- Python 3.11+
- Node.js 18+ and npm
- Active Neon PostgreSQL account and database instance

### One-Click Launch Scripts

#### Windows
```cmd
:: Launch both backend and frontend concurrently in development mode
start_dev.bat

:: Or launch individually:
run_backend.bat
run_frontend.bat
```

#### Linux / macOS
```bash
# Make scripts executable
chmod +x *.sh

# Launch both backend and frontend concurrently
./start_dev.sh

# Or launch individually:
./run_backend.sh
./run_frontend.sh
```

---

### Manual Step-by-Step Setup

#### 1. Backend Setup
```bash
cd backend
python -m venv venv

# Activate virtual environment
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Edit .env and supply your DATABASE_URL and JWT_SECRET_KEY

# Run database migrations
alembic upgrade head

# Start API server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

#### 2. Frontend Setup
```bash
cd frontend
npm install
cp .env.example .env
# Edit .env if customizing API base URL or map providers

# Start frontend dev server
npm run dev
```

The application will be accessible at:
- **Caregiver Dashboard:** `http://localhost:5173/caregiver`
- **Caregiver Login:** `http://localhost:5173/login`
- **Patient Portal Login:** `http://localhost:5173/patient/login`
- **Patient Portal Home:** `http://localhost:5173/patient/home`
- **Backend API Docs (Swagger):** `http://127.0.0.1:8000/docs`

---

### Android Mobile App (Capacitor)

SmartAssist runs as a native Android application built from the same codebase:
- **Sync & Build Android Assets:**
  ```bash
  npm --prefix frontend run build:android
  ```
- **Open Project in Android Studio:**
  ```bash
  npm --prefix frontend run android:open
  ```
- **Build Debug APK via CLI:**
  ```bash
  cd frontend/android && ./gradlew.bat assembleDebug
  ```
  *(Output: `frontend/android/app/build/outputs/apk/debug/app-debug.apk`)*

For complete details on Android prerequisites, emulator networking (`10.0.2.2`), Wi-Fi LAN setup, release signing, and troubleshooting, see:
- 📱 [Android Build Guide](docs/android-build.md)
- ⚖️ [Platform Parity Matrix](docs/platform-parity.md)
- 🔒 [Permissions & Privacy](docs/permissions-and-privacy.md)
- 🧪 [Android Manual Test Checklist](docs/android-test-checklist.md)
- 🛠️ [Android Troubleshooting](docs/android-troubleshooting.md)
- 🔥 [Firebase FCM Setup](docs/firebase-setup.md)

---

## Environment Variables Reference

### Backend (`backend/.env`)

| Variable Name | Type | Default Value | Description |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` | string | `production` | Runtime mode (`production` or `development`). Must default to production. |
| `DATABASE_URL` | string | *Required* | Managed Neon PostgreSQL connection string (`postgresql://...`). |
| `JWT_SECRET_KEY` | string | *Required* | Cryptographic secret key for signing authentication tokens. |
| `JWT_ALGORITHM` | string | `HS256` | JWT signing algorithm. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | int | `30` | Access token lifespan in minutes. |
| `CORS_ALLOWED_ORIGINS` | string | `http://localhost:5173,...` | Comma-delimited list of allowed client origins. |
| `DEFAULT_TIMEZONE` | string | `Asia/Kolkata` | Application timezone for time-of-day calculations. |
| `LOCATION_MAX_FUTURE_SKEW_SECONDS` | int | `300` | Allowed clock drift for GPS timestamps (seconds). |
| `LOCATION_STALE_AFTER_SECONDS` | int | `120` | Threshold (seconds) after which telemetry is marked STALE. |
| `SAFE_ZONE_MIN_RADIUS_METERS` | float | `10` | Minimum allowed geofence radius. |
| `SAFE_ZONE_MAX_RADIUS_METERS` | float | `50000` | Maximum allowed geofence radius. |
| `BATTERY_LOW_PERCENT` | float | `20` | Low battery alert threshold percentage. |
| `BATTERY_CRITICAL_PERCENT` | float | `10` | Critical battery alert threshold percentage. |
| `LOCATION_UPDATES_STOPPED_AFTER_MINUTES`| int | `5` | Minutes without telemetry before emitting alert. |
| `MEDICATION_RESPONSE_WINDOW_MINUTES` | int | `30` | Minutes before an unacknowledged dose is MISSED. |
| `MEDICATION_MAX_SNOOZES` | int | `3` | Maximum allowed snoozes per dose. |
| `SOS_CANCEL_WINDOW_SECONDS` | int | `10` | Grace window countdown before SOS dispatch. |
| `ML_MIN_LOCATIONS_REQUIRED` | int | `10` | Minimum telemetry observations required for ML training. |
| `ML_HISTORY_WINDOW_DAYS` | int | `30` | Days of historical GPS data fed into ML routines. |
| `ML_MAX_TRAINING_SAMPLES` | int | `2000` | Maximum recent telemetry points trained per patient. |
| `ML_FAR_FROM_CLUSTER_METERS` | float | `2000` | Distance (meters) from cluster centroid to trigger alert. |
| `HOSPITAL_SEARCH_RADIUS_METERS` | int | `5000` | Default search radius (meters) for hospital finder. |

### Frontend (`frontend/.env`)

| Variable Name | Type | Default Value | Description |
| :--- | :--- | :--- | :--- |
| `VITE_API_BASE_URL` | string | `http://localhost:8000` | Base URL for FastAPI server endpoints. |
| `VITE_TRACKING_REFRESH_INTERVAL_MS`| int | `7000` | Polling interval for live telemetry in caregiver dashboard. |
| `VITE_ENABLE_DEMO_TOOLS` | boolean | `false` | When false, demo showcase banners and mock tools are completely hidden. |
| `VITE_MAP_TILE_URL` | string | OSM Standard Tiles | Tile server URL template for Leaflet map displays. |
| `VITE_MAP_ATTRIBUTION` | string | OSM Contributors | Attribution string rendered on maps. |
| `VITE_GOOGLE_MAPS_API_KEY` | string | *Optional* | Optional browser API key if using Google Maps JS SDK. |

---

## Completed Milestones & Feature Documentation

- **T0: Baseline Verification & Environment Stabilization**
  - Standardized environment variables, unified line endings via `.gitattributes`, and resolved cross-origin and database pooler configurations.
- **T1: Demo Tooling Guardrails & Safe Cleanup**
  - Demo tools guarded behind both `ENVIRONMENT=development` and `VITE_ENABLE_DEMO_TOOLS=true`. `ENVIRONMENT` defaults strictly to `production`. Safe cleanup script prunes only `is_demo=true` records, preserving all genuine patients.
- **T2: Multi-Caregiver Patient Deletion, Unlinking & Cascading Purge**
  - `DELETE /api/patients/{id}` unlinks if other caregivers exist; cascades full deletion across 10+ dependent models (locations, safe zones, alerts, medications, doses, voice messages, SOS events) if caller is the last linked caregiver.
  - "Danger Zone" UI requires typing patient name for permanent deletion.
- **T3: Reusable LocationPicker Component**
  - Rate-limited Nominatim search (>=500ms debounce, <=1 req/s, AbortController), draggable pin with reverse-geocoding fallback, "Use My Location" GPS button, and dynamic radius circle preview with Leaflet modal invalidation.
- **T4: Multi-Patient Caregiver Map Visualization & Spiderfy**
  - Single-query window-function telemetry aggregation, stale styling (>15m) with honest relative timestamps, spiderfy radial offset for co-located patients, and "No location yet" chip rows.
- **T5: Dedicated Medication Reminder System & Full-Screen Audio Alarm**
  - Dedicated "Medicines" panel with 4 views (Prescribed, Today, Upcoming 7 Days, Adherence) and Add Medicine drawer wizard. Full-screen patient alarm overlay with looping Web Audio chimes, vibration, and mute controls. Lifespan scheduler materializes doses and triggers `MISSED` alerts.
- **T6: Alert Detail Drawer & Notification Center**
  - Unified alert-type registry (`LEFT_SAFE_ZONE` / `GEOFENCE_EXIT`). Interactive `AlertDetailDrawer` with technical evidence and mini map. Notification center bell dropdown with unread badge counter, audio chime, and toast alerts.
- **T7: SOS Emergency Distress, Grace Countdown & Caregiver Siren Banner**
  - Patient 10-second client-side grace countdown to cancel false alarms. Post-dispatch "I'm OK — Cancel SOS" resolution. Caregiver emergency top banner with map focus and audio alert.
- **T8: Battery Status Telemetry, 24h Sparklines & Staleness Detection**
  - Feature-detected W3C Battery Status API ingestion with 60-second keepalive heartbeats. Battery level pills, map popups, and 24h SVG telemetry sparklines with hysteresis alert clearing.
- **T9: ML Anomaly Detection & GeoLife Movement Routines**
  - Equirectangular projection relative to patient median coordinates. Stay-Point K-Means with silhouette-score automated $k \in [2, 8]$ selection. Calibrated Isolation Forest with $k$-of-$n$ temporal noise smoothing. Verified on GeoLife trajectory benchmark (F1: 91.80%, ROC-AUC: 0.9893).
- **T10: Explainable Risk Gauge, Kinematics & Habituation Clusters**
  - SVG circular risk gauge (0-100), transport mode pills, plain-language factor breakdown, embedded habituation cluster mini-map, and kinematics metrics (tortuosity, radius of gyration, velocity). Honest "Insufficient Data" progress state when under 20 observations.
- **T11: Reassuring Voice Messages for Alzheimer's Patients**
  - Bi-directional voice communication: patient audio recording with 60s auto-stop; caregiver audio player with speed adjustment (0.75x-1.5x) and text speech synthesizer. Persistent database bytea storage.
- **T12: Vehicle Transit, Overspeed Detection & Dynamic Colored Trip Trails**
  - Multi-tier transport classifier (Stationary, Walk, Run, Bike, Car/Bus, Train/Fast) with GPS teleport spike filtering. Color-coded trip trails on map with interactive segment tooltips.
- **T13: Multi-Tenant Security Isolation Matrix & End-to-End Patient Lifecycle Suite**
  - Cross-caregiver 404 tenant isolation, patient role restrictions (403), tracking token SHA-256 verification, and 16-stage end-to-end integration lifecycle test against live Neon PostgreSQL.

---

## Testing & Verification

### Running Backend Tests (pytest)
Runs against the live Neon PostgreSQL database (with automatic fixture isolation and cleanup):
```bash
# In backend virtual environment
python -m pytest tests/ -v
```

### Running Security & E2E Suites
```bash
python -m pytest tests/security/test_security_matrix_t13.py -v
python -m pytest tests/e2e/test_full_patient_lifecycle_e2e.py -v
```

### Running Frontend Tests (Vitest)
```bash
cd frontend
npm test -- --run
npm run lint
npm run build
```
