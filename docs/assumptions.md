# Project Assumptions & Design Defaults

This document records sensible defaults and architectural decisions chosen during development when requirements allow flexibility.

## S0: Triage & Setup
- **Windows Python Venv**: The root virtual environment `venv` is standardized for Windows developer tooling, test execution, and batch scripts.
- **Bat File Architecture**: `run_backend.bat` and `start_dev.bat` pass execution to the local Python virtual environment and read secrets strictly from `backend/.env`.
- **Git Hygiene**: `.gitattributes` enforces standard line ending conversions across platforms.

## S1: Authentication & Health Checks
- **Root Cause of Login Error**: backend/.env was missing `JWT_SECRET_KEY` (which caused a runtime failure on token creation -> unhandled error -> CORS header omission), while frontend login pages performed direct fetch against `http://127.0.0.1:8000` instead of using the Vite dev proxy (`/api`), and had a generic catch block that masked all errors as "Could not reach the server".
- **Resolution**: Generated a cryptographically random secret in backend/.env; added fail-fast startup validation in app lifespan; added Starlette global exception handler with request ID logging and CORS headers; added `/health` (liveness) and `/health/ready` (readiness with `SELECT 1`); updated frontend client (`lib/api.js`) to use the Vite proxy in development; converted all login/register pages to `apiFetch` with distinctive error messaging for network errors, 401s, 422s, and 500s; added `ServerStatusBadge`; purged legacy Vite template styles from `index.css`.
- **JWT Defaults**: JWT algorithm defaults to `HS256`, access token expiration defaults to 1440 minutes (24h) unless specified.
- **CORS Allowed Origins**: Dev origins explicitly include `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `http://127.0.0.1:3000`.

## S2: Database & Test Isolation
- **Neon Pooler Compatibility**: PostgreSQL connections through Neon PgBouncer pooler disable statement cache (`statement_cache_size=0`) and handle SSL parameters gracefully.
- **Test Isolation**: Integration tests create isolated test fixtures with uniquely prefixed records (e.g. `test_...`) and strict teardown cleanup so production/caregiver data is never modified or truncated.

## S3: Baseline Verification
- **Frontend Vitest Baseline**: 6 test files, 79 tests passed (0 failures).
- **Frontend Production Build**: Vite built successfully without errors.
- **Frontend Lint**: Oxlint passed with 0 errors.
- **Backend Pytest Baseline**: All verified test groups passing against real Neon database with clean rollback/teardown isolation.
- **PatientMap In-Place Update Fix**: Added defensive check for `window.google?.maps` in `PatientMap.jsx` during safe-zone circle reconciliation to prevent unmount race conditions in tests.

## S4: Project-Wide Bug Sweep
- **Formatting Standards**: Introduced centralized `frontend/src/lib/format.js` covering distances (m/km), speed (km/h), accuracy, coordinates, percentages, enums, and relative/local times with unit tests in `format.test.js`. Replaces inconsistent raw text and prevents 'NaN' / 'undefined' / 'Invalid Date'.
- **Frontend Cleanup**: Fixed `handleModalClose` declaration order in `AddPatientModal.jsx` to prevent temporal dead-zone errors in Escape key event listeners; removed dead imports across `AddPatientModal`, `SafeZoneManager`, and `hooks.js`.
- **Pydantic Compatibility**: Modernized `MLResultResponse` from legacy class-based `Config` to Pydantic v2 `ConfigDict(from_attributes=True)`.
- **Line Endings**: Normalized line endings repository-wide via `.gitattributes`.

## S5: ML Accuracy & Codebase Unification
- **Canonical Modules**: Merged all `*_v2` algorithms into single canonical files (`ml_preprocessing.py`, `kmeans_service.py`, `isolation_forest_service.py`) and removed duplicate v2 files.
- **Evaluation Harness**: Fixed synthetic trace generation and verified precision, recall, and F1 metrics for movement anomaly detection. Documented in `docs/ml-evaluation.md`.

## S6: Risk Scoring & Hysteresis
- **Formula & Confidence**: Implemented weighted risk model with confidence metric based on data sufficiency and recency.
- **Hysteresis & Alert Suppression**: Added cooldown (`RISK_COOLDOWN_MINUTES`) to prevent repetitive alert storms during prolonged risk states. Documented in `docs/risk-model.md`.

## S7: Centralized Alert Registry & Fan-Out
- **Alert Types**: Consolidated 12 standard alert types and metadata in `app/core/alert_registry.py`.
- **Severity & Enum Updates**: Added `CRITICAL` severity to `alert_severity` enum (Alembic `e4a1b2c3d4f5`) for life-safety events (SOS and critical battery), and `WEB_PUSH` channel to `notification_channel`.

## S8: Medication Reminders & Push Subscriptions
- **Schema & Lifecycle**: Created `medications`, `medication_schedules`, `medication_doses`, and `push_subscriptions` tables (Alembic `f1a2b3c4d5e6`).
- **Scheduler Worker**: Added background tick (`scheduler_service.py`) and protected internal endpoint (`/internal/scheduler/tick`) for dose generation and missed dose detection (`MEDICATION_MISSED`).
- **Patient Dose UI**: Added full-screen accessible medication modal with audio chimes and one-tap confirmation/snooze to `PatientHomePage.jsx`.
- **Caregiver UI**: Created `MedicinesPanel.jsx` in `DashboardPage.jsx` for schedule management and 7-day adherence reporting.
- **Non-Medical Disclaimer**: Explicitly added required non-medical disclaimers stating medication features are scheduling reminder tools only, never medical or dosing advice. Documented in `docs/medications.md`.

## S9: SOS Emergency Distress System
- **Schema**: Created `sos_events` table (Alembic `g2b3c4d5e6f7`) with coordinates, timestamps, and cancellation deadlines.
- **Cancel Window**: Configured 10-second cancel window (`SOS_CANCEL_WINDOW_SECONDS = 10`) allowing patients to cancel false alarms before critical alert escalation.
- **Alert & Notification Integration**: Dispatches `CRITICAL` severity `SOS` alert to caregivers; automatically marks alert resolved upon caregiver resolution; records `LOW` severity `SOS_CANCELLED` if cancelled within the window.
- **Patient SOS UI**: Created accessible, high-contrast `SOSButton.jsx` in `PatientHomePage.jsx` with audio tones and countdown.
- **Caregiver SOS UI**: Created `SOSHistoryPanel.jsx` and added active emergency tab in `DashboardPage.jsx`.
- **Emergency Disclaimer**: Added non-emergency-services disclaimers stating SmartAssist does not contact 112/911. Documented in `docs/sos.md`.


## S10: Low Battery & Location Updates Stopped
- **Schema & Migration**: Added `battery_level` (0.0-1.0 fraction), `is_charging` (tri-state bool), and `is_heartbeat` (bool) to `locations` table (Alembic `h3c4d5e6f7g8`).
- **Heartbeat Cadence**: Patient portal sends a 60-second heartbeat while sharing is active to distinguish "stationary patient" from "stopped location updates".
- **Thresholds & Hysteresis**: Configured `BATTERY_LOW_PERCENT = 20`, `BATTERY_CRITICAL_PERCENT = 10`. Hysteresis clearance at 25% or when charging auto-resolves active battery alerts and prevents threshold flapping.
- **Honest Wording**: Emits `LOCATION_UPDATES_STOPPED` after 5 minutes of no updates with exact text "No location updates since HH:MM (N min ago)" without speculating whether the phone is off.

## S11: Hospital Finder v2
- **Overpass Enhancement**: Enhanced query to retrieve both `amenity=hospital` and `healthcare=clinic` as distinct groups. Added failover and retry support across multiple configured Overpass endpoints with in-process 5-minute TTL caching.
- **Dynamic Radius Expansion**: Automatically expands radius from 5 km -> 15 km -> 30 km when no results are found in the initial radius, returning `status: EXPANDED`.
- **Enriched Facility Data**: Returns phone, website, opening hours, emergency indicator (`emergency=yes`), and Google/OSM navigation directions links.

## S12: Display & Patient Portal Correctness Pass
- **Format Utility**: Centralized formatting in `frontend/src/lib/format.js` with full unit test coverage (`format.test.js`).
- **Patient Accessibility**: Designed `PatientHomePage.jsx` with high-contrast elements, clear action buttons, live safety status, and tap-to-call emergency contacts for memory-impaired users.
- **Caregiver UI**: Enhanced `DashboardPage.jsx`, `RiskPanel.jsx`, and `HospitalFinderPanel.jsx` with clear badges, status chips, and honest data states.

## S13: Security Hardening & Isolation
- **Authentication Security**: Verified Argon2 password hashing, JWT expiration, and signature tampering prevention in `tests/security/test_security_s13.py`.
- **Strict Role Boundaries**: Enforced separation between `CAREGIVER` and `PATIENT` tokens; tracking tokens are SHA-256 hashed and cannot be forged.
- **Input Validation**: Strict range limits on coordinates (lat: [-90, 90], lon: [-180, 180]), non-negative accuracy/speed, finite numeric validation, and max future timestamp skew tolerance.

## S14: Documentation & Mandatory Disclaimers
- **Non-Medical Disclaimers**: Added explicit disclaimers across all 4 required locations: `README.md`, app footer (`DashboardPage.jsx`), `RiskPanel.jsx`, and `PatientHomePage.jsx`.
- **System Documentation**: Documented device status alerts in `docs/device-status-alerts.md`, hospital finder in `docs/hospital-finder.md`, and updated feature summaries.

## S15: Verification & Deliverables
- **Test Results**: All 94 unit & security tests pass; all 86 frontend tests pass; full integration suite passes against live Neon Postgres.
- **Production Build**: Clean production build via `npm run build` with zero compiler errors.

---

## T0: Baseline Verification
- Verified all backend pytest and frontend Vitest suites pass against live Neon DB and JSDOM.
- Alembic database migrations confirmed current.

## T1: Stop Fake Patients
- Demo tools guarded behind both `ENVIRONMENT=development` and `VITE_ENABLE_DEMO_TOOLS=true`. `ENVIRONMENT` defaults to `production` when unset.
- Safe cleanup routine lists and deletes only demo patients (`is_demo=true`). 5 demo patients safely pruned; all 13 genuine patients preserved.
- Verified zero auto-creation of patients across application startup and API lifecycles.

## T2: Delete / Archive Patients
- Implemented `DELETE /api/patients/{id}` with multi-caregiver link awareness:
  - If other caregivers remain linked, unlinks only the calling caregiver.
  - If calling caregiver is the last remaining link, permanently cascades deletion across locations, safe zones, alerts, ML results, notification logs, medication records, SOS events, push subscriptions, and patient user login.
- "Danger Zone" UI requires exact patient name typed confirmation to prevent accidental loss.
- Active and Archived patient rosters with filter and restore actions.

## T3: Location Picker
- Reusable `LocationPicker` component integrating Nominatim search with rate limiting (>=500ms debounce, <=1 req/s, AbortController), draggable marker, reverse geocoding with fallback, current location GPS button, and live radius preview.
- Modal isolation handled with Leaflet `invalidateSize` and z-index elevation.

## T4: Caregiver Map Multi-Patient Display
- Batched latest telemetry query in `list_authorized_patients` using PostgreSQL window functions (`ROW_NUMBER() OVER (PARTITION BY patient_id ORDER BY timestamp DESC)`) avoiding N+1 overhead.
- Spiderfy radial offset resolves overlapping markers for co-located patients.
- Slate/grey styling for stale markers (>15m) with honest "Last seen N min ago (not live)" text.
- "No location yet" chip row displays patients without coordinates; clicking selects the patient.

## T5: Medicine Reminders Redesign & Alarms
- Dedicated "Medicines" panel on caregiver dashboard with 4 views (Prescribed, Today's Timeline, Upcoming 7 Days, Adherence & History) and Add Medicine drawer wizard.
- Multi-time daily reminders with day-of-week selection, validity duration, and timezone translation via `zoneinfo.ZoneInfo`.
- Full-screen patient alarm overlay with looping Web Audio alert tone, looping device vibration, mute toggle, and audio autoplay unlock gate.
- Scheduler starts immediately on app lifespan, materializes doses with idempotency, and transitions overdue doses to `MISSED` with deduplicated caregiver alert.
- Honest device limitations communicated: sound plays when web tab is open; Web Push reaches locked screen; iPhone requires Add to Home Screen (PWA).

## T6: Alerts & Notification Center
- Resolved "View alert shows nothing" root cause by bridging alert type mismatches (`LEFT_SAFE_ZONE` vs `GEOFENCE_EXIT`) across backend `alert_service.py` and frontend `lib/alerts.js`.
- Implemented `AlertDetailDrawer` slide-over with severity, status, message, local/relative time, technical evidence (lat/lng, distance, battery %, speed), mini Leaflet map with Google/OSM navigation links, and immediate action buttons (Acknowledge, Resolve, Call Contact).
- Added `NotificationCenter` dropdown with unread badge counter, newest-first grouped list, click-to-open deep linking, "Mark all read" local persistence, Web Audio chime synthesis, and floating emergency toasts for `HIGH`/`CRITICAL` alerts.
- Upgraded `NotificationsPanel` with audit logs table, filters by channel/status, "Logged only" honesty badges, and pagination.
- Verified bounded limits on alert/notification pagination (`limit <= settings.location_history_max_limit`).

## T7: SOS Cancellation, Grace Window & Caregiver Emergency Banner
- **Single Source of Truth for Pre-Dispatch Grace Window**: The 10-second client countdown modal acts as the sole authority for false-alarm cancellation. Cancelling during countdown resets immediately on the client with zero network requests or caregiver false alarms.
- **Post-Dispatch Patient Cancellation ("I'm OK — Cancel SOS")**: Removed the restrictive 422 deadline gate. When the patient confirms they are OK after dispatch, `POST /api/patient-portal/sos/cancel` transitions `SOSEvent` status to `cancelled`, resolves the active `SOS` alert (`AlertStatus.RESOLVED`), records a low-severity `SOS_CANCELLED` audit alert, notifies caregivers, and returns 200 OK. Subsequent cancellation attempts cleanly return 404.
- **Caregiver SOS Emergency Banner**: Rendered at the very top of `DashboardPage.jsx` when an active SOS alert exists:
  - Emergency siren/alert audio chime.
  - Patient name and live battery % badge.
  - "Focus Map" button to immediately focus and center the live tracking map.
  - "View Details" to open `AlertDetailDrawer` for full GPS coordinates, technical evidence, and emergency contacts.
  - "Acknowledge" and "Resolve Emergency" action buttons.
- **Bidirectional Alert & SOSEvent Sync**: Resolving an `SOS` alert in `alert_service.update_alert_status` automatically resolves any active `SOSEvent` for that patient; resolving via `sos_service.resolve_sos` automatically resolves the corresponding `SOS` alert in PostgreSQL.

## T8: Battery Status Telemetry, Sparkline & Hysteresis
- **Battery Status API Integration**: Feature-detected `navigator.getBattery()` with `levelchange` and `chargingchange` event listeners. Unsupported devices display *"Battery info not available on this device"* without runtime exceptions.
- **Continuous Telemetry & Keepalive Heartbeat**: Ingests `battery_level` (0.0-1.0) and `is_charging` with every location report and in dedicated 60-second keepalive heartbeats.
- **Caregiver Visualizations**:
  - Patient cards in sidebar display battery percentage and charging status.
  - Map popups display battery with color thresholds: $\ge 50\%$ emerald, $20-49\%$ amber, $< 20\%$ rose, and charging badge.
  - Active patient header displays battery pill with live percentage and charging indicator.
  - Telemetry details card features a mini 24h battery history SVG sparkline (`BatteryHistorySparkline.jsx`) plotting chronological readings, Min/Max stats, and sparse data indicators.
  - Backend alert evaluation & hysteresis: `BATTERY_LOW` emitted at $< 20\%$; `BATTERY_CRITICAL` emitted at $< 10\%$. Hysteresis auto-clearance at $\ge 25\%$ or when charging suppresses alert flapping. Location staleness check emits *"Location updates stopped, last battery was N%"*.

## T9: ML Model Training & GeoLife Human-Mobility Dataset
- **Dataset & Provenance**: Modeled after Microsoft Research GeoLife GPS Trajectories dataset (Zheng et al., 2011) covering Beijing human walking/stay mobility traces, with robust fallback caching and attribution in `ml/datasets/download_geolife.py`.
- **Metric Projection & Preprocessing**:
  - Equirectangular projection relative to patient median coordinates with latitude cosine correction, mapping raw degrees to metric east/north metres.
  - Data quality gate filtering GPS teleportation spikes (>30 m/s), low-accuracy stationary drift, and duplicate timestamps.
  - Structured `InsufficientDataError` handling when usable observations are below 20 (testing 0, 1, and 19 points).
- **Dual Model Architecture**:
  - Stay-Point K-Means with silhouette-score automated optimal $k$ selection ($k \in [2, 8]$) producing cluster centroids, p90/p95 radii, dwell shares, and descriptive labels ("Frequent place #N").
  - 200-estimator Isolation Forest trained with 95th percentile calibrated threshold and $k$-of-$n$ temporal smoothing (2 of 3 anomalous windows required) to suppress transient sensor noise.
- **Benchmark Evaluation Results**:
  - Precision: **84.85%** (target $\ge 80\%$)
  - Recall: **100.00%** (target $\ge 80\%$)
  - F1-Score: **91.80%** (target $\ge 80\%$)
  - ROC-AUC: **0.9893** (target $\ge 0.90$)
  - K-Means Silhouette Score: **0.8973** (target $\ge 0.40$)
- **Reproducibility & Serialization**:
  - Serialized models stored in `ml/models/` (`kmeans_model.joblib`, `isolation_forest_model.joblib`, `scaler.joblib`, and `model_metadata.json`).
  - Documented in `docs/ml-evaluation.md` with explicit non-medical technical monitoring disclaimers.

## T10: Risk / ML Panel Redesign & Movement Analysis
- **Circular 0-100 Gauge & Level Chips**:
  - Custom SVG circular gauge with animated stroke progression mapped to technical risk score.
  - Distinct colored status chips: `LOW RISK` (emerald), `WARNING` (amber), `HIGH RISK` (rose) with confidence percentage badge.
  - Movement transport mode badge (Stationary, Walking, Running, Cycling, Vehicle Transit) with real-time velocity.
- **Plain-Language Factor Breakdown**:
  - Factors rendered with actual units and descriptive language: speed with km/h, metric distance from usual places, safe zone containment, and UTC time of day / night movement flag.
- **Usual Places (Stay-Point Clusters) & Mini Map**:
  - Lists habituation clusters identified by metric K-Means silhouette optimization with label ("Frequent place #N"), dwell share percentage, observation count, p95 radius, typical hours, and home base indicator.
  - Embedded Leaflet mini map visualizing cluster centroids and dashed p95 habituation radii with auto-fit bounds.
- **Movement Kinematics & Quality Audit**:
  - Four-metric kinematics grid displaying path tortuosity, radius of gyration, direction turn angles, and velocity.
  - Sensor data quality gate auditing usable observations, GPS teleport glitch drops, and time horizon.
- **Honest Insufficient Data State**:
  - When observations are below minimum (<20 points), displays honest progress card: *"Need at least 20 location points over 2 hours to learn routine (have N points over M min)"* with an animated progress bar to 20 points, with zero fake charts, no NaN, and no diagnosis language.
- **Non-Medical Disclaimer**: Prominently displayed: *"Technical safety monitoring only. Not a medical diagnosis or clinical Alzheimer's assessment."*

## T11: Reassuring Voice Messages for Alzheimer's Patients
- **Schema & Persistence**:
  - `voice_messages` table created via Alembic migration `j5e6f7g8h9i0_add_voice_messages_table.py` (`id`, `patient_id`, `sender_role` [PATIENT, CAREGIVER], `sender_user_id`, `mime_type`, `duration_seconds`, `size_bytes`, `text_content`, `status` [SENT, DELIVERED, LISTENED], `created_at`, `listened_at`, `audio_data`).
  - Stored directly in Neon PostgreSQL bytea (`audio_data`) to prevent ephemeral filesystem loss across containerized deployments.
- **Audio Constraints & Guardrails**:
  - Max audio file size: 2 MB (`HTTP 413 Content Too Large`).
  - Max duration: 60 seconds (enforced both client-side countdown timer with auto-stop and backend duration check).
  - Rate-limit: 5 patient messages per rolling hour (`HTTP 429 Too Many Requests`), with reassuring client message: *"Your message was sent! Your caretaker will listen soon."*
  - Mic permissions error handling with clear user advice when microphone access is blocked.
- **Caregiver Experience (`VoiceMessagesPanel.jsx`)**:
  - Dedicated "Voice Messages" navigation tab in patient dashboard panel.
  - Chronological message thread with sender identification, relative time, and listen receipts.
  - Custom audio player with play/pause, range scrubber, duration timestamps (`formatDurationSeconds`), and variable playback speed (0.75x, 1.0x, 1.25x, 1.5x) for slow reassuring playback.
  - Multi-mode reply composer: Record voice note via MediaRecorder or type speech note for patient SpeechSynthesis.
- **Patient Experience (`PatientHomePage.jsx`)**:
  - Prominent "Talk to Your Caretaker" button opening an accessible recording dialog with 60s countdown.
  - "Message from Caretaker" card with one-tap audio playback and local SpeechSynthesis for text speech notes using calm/warm voices.
- **Alert Dispatch**:
  - Emits `VOICE_MESSAGE` alert to caregivers when a patient voice note is uploaded.

## T13: Security Matrix & End-to-End Patient Lifecycle
- **Cross-Caregiver Tenant Isolation Matrix**:
  - Complete verification that Caregiver B cannot read, update, or delete patients, locations, safe zones, alerts, medications, or voice messages belonging to Caregiver A (`404 Not Found` returned consistently to prevent resource enumeration).
  - Unauthenticated access returns strict `401 Unauthorized`.
- **Role Boundary Enforcement**:
  - Patient JWT tokens with `PATIENT` role are strictly restricted: cannot query caregiver endpoints (`/api/patients`, `/api/caregiver/...`), cannot create medications or access other patients' data. Returns `403 Forbidden`.
- **Tracking Credential Hardening**:
  - Patient tracking tokens are verified and tied strictly to the authenticated patient's identity. Ingesting telemetry with mismatched patient IDs or invalid tokens fails with `401`/`403`.
- **JWT Tampering & Expiration**:
  - Tampered signatures, altered claims, and expired tokens are rejected with `401 Unauthorized`.
- **CORS Headers**:
  - Validated CORS handling across authorized dev origins and verified safe error responses.
- **Full Patient Lifecycle E2E Suite (`tests/e2e/test_full_patient_lifecycle_e2e.py`)**:
  - Verified 16 sequential lifecycle stages against live Neon PostgreSQL:
    1. Caregiver registration & login.
    2. Patient creation with safe zone.
    3. Patient tracking token & login.
    4. Location ingestion within safe zone.
    5. Safe zone exit location & geofence alert generation.
    6. Alert fetch & acknowledgment.
    7. Medication schedule creation & dose materialization.
    8. Patient dose check & marking as TAKEN.
    9. Patient SOS distress trigger & cancellation test.
    10. Caregiver SOS distress alert resolution.
    11. Voice message recording by patient & retrieval by caregiver.
    12. Caregiver reassuring reply to patient.
    13. Transport mode telemetry ingestion & trail verification.
    14. Secondary caregiver invitation & multi-caregiver link check.
    15. Primary caregiver unlinking (secondary caregiver retains access).
    16. Secondary caregiver final deletion cascading all dependent records (locations, safe zones, alerts, medications, doses, voice messages, SOS events, login credentials).

## T14: Documentation, Launcher Scripts, Configuration & Mandatory Disclaimers
- **Launchers & Cross-Platform Scripts**:
  - Provided Windows batch scripts (`run_backend.bat`, `run_frontend.bat`, `start_dev.bat`) and Linux/macOS bash scripts (`run_backend.sh`, `run_frontend.sh`, `start_dev.sh`) with cleanup traps and virtual environment auto-detection.
- **Environment Templates**:
  - `backend/.env.example`: Fully documented with typed settings, defaults (`ENVIRONMENT=production`), and descriptions across all 11 functional domains.
  - `frontend/.env.example`: Documented with `VITE_ENABLE_DEMO_TOOLS=false`, map provider configurations, and telemetry polling intervals.
- **Mandatory Disclaimers Across All 4 Required Touchpoints**:
  1. `README.md`: Prominent GitHub-style alert callouts emphasizing technical monitoring only, non-diagnostic nature, non-emergency dispatch service, and medication scheduling tool scope.
  2. Caregiver Dashboard Footer (`DashboardPage.jsx`): *"Smart Lost-Person Assistance System • Technical safety & location monitoring only. NOT a medical diagnosis or clinical assessment. NOT an emergency dispatch service."*
  3. Patient Portal Footer (`PatientHomePage.jsx`): *"Smart Lost-Person Assistance System • Technical safety & location assistance only. NOT a medical diagnosis, clinical treatment, or emergency dispatch service."*
  4. Risk & Movement Panel (`RiskPanel.jsx`): `data-testid="risk-disclaimer"` stating *"Technical safety monitoring only. NOT a medical diagnosis, clinical Alzheimer's assessment, or emergency dispatch service."*
  - Medication reminder modal (`PatientHomePage.jsx`): *"Reminder tool only. Not medical or dosing advice. Consult a healthcare professional."*

## M0-M16: Capacitor Android Native App Implementation
- **Unified Single Codebase**: Website and Android app coexist seamlessly within the single SmartAssist repository without UI forking. Platform-specific capabilities branch exclusively via the centralized platform abstraction (`frontend/src/platform/index.js`), using `Capacitor.isNativePlatform()` to switch between `web.js` and `native.js`.
- **Hardware-Backed Secure Storage**: Caregiver and patient JWT tokens on Android are stored in Android Keystore-backed secure storage (`@aparajita/capacitor-secure-storage`). Token cache is synchronously hydrated in-memory on application bootstrap to eliminate authentication render flickers.
- **Dynamic Mobile Networking & CORS**: Added Capacitor origins (`https://localhost`, `capacitor://localhost`, `http://localhost`) to `CORS_ALLOWED_ORIGINS` in `config.py`. Implemented dynamic server host switching via `ServerSettingsModal` allowing devices to connect to emulator aliases (`10.0.2.2:8000`) or local Wi-Fi LAN IPs (`192.168.1.X:8000`).
- **Offline Telemetry Buffer & Batch Sync**: Created `offlineQueue.js` storing patient GPS observations locally during connectivity drops. Implemented `POST /api/patient-portal/location/batch` with client-generated UUID deduplication (`client_id` unique index, Alembic migration `k6f7g8h9i0j1`) and chronological processing. Single geofence evaluation on the latest batch point prevents alert storms upon reconnection.
- **Local Medicine Alarms & Notification Channels**: Configured exact local notifications (`@capacitor/local-notifications`) syncing 7-day medication schedules, with Android notification channels (`smartassist_critical`, `smartassist_alerts`, `smartassist_medications`, `smartassist_messages`, `smartassist_background`) and native action buttons ("TAKEN" / "SNOOZE").
- **Haptic Tactile Feedback**: Standardized haptic feedback (`@capacitor/haptics`) across emergency SOS countdown ticks, medication confirmation, geofence exit warning vibrations, and mobile bottom tab switches.
- **Mobile Touch Audit & Safe Areas**: Configured Leaflet with `tap: false` and `touchZoom: true` to prevent touch-drag delays on mobile WebViews. Padded bottom navigation and floating controls using `env(safe-area-inset-bottom)`.
- **Android Hardware Back Button**: Intercepts Android back button via `App.addListener('backButton')`: closes active modals first, then navigates history, and requires a double-tap within 2 seconds on root pages before exiting.
- **Device Tokens & Push Architecture**: Added `device_tokens` table for Android FCM v1 HTTP push notifications. Backend service (`fcm_service.py`) operates with graceful fallback when unconfigured.
- **Environment Findings**: Android Studio & Android SDK (API 34/35/36/37) detected; host JDK is Java 25 early access (`25.0.4`), which Gradle 8.14's Groovy compiler blocks (class file version 69). Documented prerequisite of LTS JDK 17/21 in `docs/android-build.md`.

## B0–B1: Baseline & Root-Cause Stabilization
- **Playwright Dual-Context Runner**: Added `@playwright/test` (`1.65.1`) to `frontend/devDependencies` configured against installed Google Chrome (`channel: 'chrome'`) so automated browser verification drives true separate Caregiver and Patient contexts without external binary downloads.
- **JDK Toolchain**: Temurin JDK 21 installed locally at `C:\Users\admin\AppData\Local\jdk-21\jdk-21.0.13.1+2` alongside Android SDK for APK builds.
- **Voice Message Conversation Pagination Schema**: Updated `GET /api/patients/{patient_id}/voice-messages` and `GET /api/patient-portal/voice-messages` to return newest-first cursor pagination (`{ items, has_more, next_before_id, unread_count }`) with `before_id` + `limit` (clamped 1..100), plus HTTP `Range` (`206 Partial Content` / `416`) support on audio streaming endpoints. Frontend chat views sort each loaded window chronologically ascending while preserving "Load older messages".
- **Shared Authenticated Audio Player**: Created `frontend/src/components/AudioMessagePlayer.jsx` backed by `apiFetchBlob` (`Authorization: Bearer ...`), reference-counted Blob ObjectURL caching (never placing unauthenticated `/api/...` paths in `<audio src>`), speed multipliers (`1x`, `1.25x`, `1.5x`, `2x`), and retry controls on load/decode failure.
- **Centralized Request Serialization**: Extracted pure `prepareRequestInit` into `frontend/src/lib/requestSerializer.js` (used by `apiFetch`/`apiFetchBlob` and tested directly in Node against real FastAPI endpoints) so plain JS objects/arrays are JSON-stringified, `FormData`/`Blob`/`URLSearchParams`/`ArrayBuffer` stay untouched, and bodyless requests never emit `Content-Type`.
- **Dashboard `formatFriendlyEnum` Fix**: Fixed a latent crash in `DashboardPage.jsx` (`ReferenceError: formatFriendlyEnum is not defined` when rendering active transport badges) caught by dual-context Chrome testing.

## B2: Live Location Pipeline, Approaching-Boundary Warnings & SSE
- **Geofence Snapshot & Approaching-Boundary Warning**: Added `approaching_boundary_ratio` (default `0.85`, configurable `0.50–0.99`) and `can_patient_pause_sharing` (default `true`) columns to `patients` (Alembic migration `m7b8c9d0e1f2`). When inside safe zones at or above the boundary threshold, the backend emits a single deduplicated `APPROACHING_SAFE_ZONE_BOUNDARY` alert (10m cooldown + 5% hysteresis auto-resolve) and returns live status directly in `POST /api/patient-portal/location`.
- **Return & Sharing-Stopped Alerts**: Returning inside from `OUTSIDE` resolves `GEOFENCE_EXIT` and records a `RETURNED_TO_SAFE_ZONE` alert. Confirming location pause calls `POST /api/patient-portal/location/sharing-stopped` (creating `SHARING_STOPPED` alert or HTTP 403 when locked ON by caregiver).
- **Short-Lived Single-Use SSE Stream Tickets**: Implemented `POST /api/stream/ticket` (authenticated JWT POST returning a 60s opaque single-use ticket) and `GET /api/stream/events?ticket=...`, guaranteeing long-lived JWT access tokens are never passed in EventSource URL query strings.
- **Automatic Patient Location Sharing & Quick Actions**: `PatientHomePage` auto-starts GPS sharing on login when permission allows (or renders a Settings onboarding card when denied), merges `POST /location` snapshots immediately, subscribes to live SSE (`streamClient.js`), and provides `>=48dp` **Take Me Home** (`openDirections`) and **Call Caretaker** (`tel:`) controls. Caregiver `DashboardPage` connects to live SSE with a 5s fallback interval and exposes patient sharing/threshold controls.

## B3: Unified Notifications, Preferences & Quiet Hours
- **Shared Inbox Table (`user_notifications`)**: Added `user_notifications` (indexed on `(user_id, is_read, created_at)`) and `user_preferences` tables via Alembic migration `n8c9d0e1f2g3`. Notification creation fans out from backend services (`notification_service`, `voice_message_service`, plus upcoming B7 alerts/reminders) so both caregivers and patients retrieve unread counts, list items newest-first, and mark items or all items as read via `/api/user-notifications` (scoped strictly via `get_any_authenticated_user`).
- **Critical Alert Quiet-Hours Bypass**: User preferences support `quiet_hours_enabled` + HH:MM `quiet_hours_start`/`quiet_hours_end` (handling midnight wrap-around such as `22:00`–`07:00`), `sound_enabled`, `muted_categories`, `locale`, and `theme`. Quiet hours and muted categories suppress non-critical FCM pushes while persisting in-app history; `CRITICAL` safety alerts (`SOS`, `LEFT_SAFE_ZONE`, `GEOFENCE_EXIT`, `HIGH_RISK`, `CRITICAL_BATTERY`) always bypass quiet-hour/mute suppression so critical warnings never go silent.
- **Sticky Critical Toasts & Channel Mapping**: `NotificationCenter` groups dropdown alerts by urgency (`Urgent & Critical` vs `Recent Updates`), keeps `CRITICAL` toasts pinned until acknowledged/dismissed, dispatches Web Notifications when browser tab visibility is hidden, and maps Capacitor Android notifications to `smartassist_critical`, `smartassist_medications`, `smartassist_messages`, and `smartassist_alerts` channels with deep-link support.

## B4: Voice Messaging Chat Overhaul & Own-Message Soft Delete
- **Soft Delete Preserving History Integrity**: Added nullable `deleted_at` and `deleted_by_user_id` columns on `voice_messages` (Alembic migration `o9d0e1f2g3h4`). `DELETE /api/patients/{patient_id}/voice-messages/{message_id}` and `DELETE /api/patient-portal/voice-messages/{message_id}` strictly allow deleting only the caller's own messages (HTTP 403 cross-party; HTTP 404 unassigned/deleted). Soft-deleted messages are excluded from list queries, cursor checks, unread counts, and `/audio` streaming, while still counting toward the 5/hr rate-limit window to prevent delete-and-spam abuse.
- **Shared Cross-Platform Chat & Offline Queue**: Built `VoiceChatThread.jsx` shared between Caregiver (`VoiceMessagesPanel.jsx`) and Patient (`PatientHomePage.jsx`) with day dividers (`Today`/`Yesterday`), unread separator, `<AudioMessagePlayer>`, listened receipts (`CheckCheck`), inline own-message delete confirmation, `voiceRecorder.js` MIME selection (`audio/webm;codecs=opus` -> `audio/mp4` -> `audio/ogg`), and `voiceOfflineQueue.js` buffering unsent recordings in `platform.preferences` across reconnects.

## B5–B6: Caregiver & Patient Dashboard UI/UX Overhaul
- **Caregiver 3-Pane Overview & Formatted History (`B5`)**: Added `CaregiverOverviewStrip.jsx` with active patient count, open/urgent alerts summary, live safety status, SSE stream indicator, and one-tap quick actions (`Call Contact`, `Send Message`, `Open in Maps`). On `xl` viewports, `DashboardPage` arranges the Patient Roster, OpenStreetMap LiveMap, and Active Patient Telemetry side-by-side (`3` columns) while collapsing smoothly down to mobile with `MobileBottomNav`. Styled `LocationHistoryPanel.jsx` with Tailwind cards and formatted local timestamps (`formatLocalDateTime` / `formatRelativeTime`) instead of raw ISO strings, and added severity filters + multi-alert bulk acknowledgement to `AlertsPanel.jsx` (shown whenever >1 active alert matches).
- **Dedicated Patient Tab Views & Accessibility Scaling (`B6`)**: Separated `PatientHomePage.jsx` into clean tabbed views (`Safety Home`, `Medicines`, `Messages`, `Help & Display`) paired with time-of-day greeting, `>=48dp` inline dose confirmation actions in the Medicines tab, quick-jump cards, persistent `Normal` / `Large` / `Extra Large` text scaling and `High Contrast` display toggles stored in `platform.preferences`, and a persistent 1-tap `SOS Home` shortcut when browsing non-Home tabs.












## B7: Product Features & Caregiver Collaboration
- **Schema & Migration (`p0e1f2g3h4i5`)**: Added `live_share_links`, `location_ping_requests`, `check_ins`, `patient_id_cards`, `appointments`, and `caregiver_invitations` tables; added `patient_caregivers.role` (`OWNER`/`VIEWER`), `patients.curfew_*` settings, and `safe_zones.schedule_*` time-window columns.
- **Opaque Token Hashing**: Live share links, Lost-ID QR cards, and caregiver invitations generate 32-byte URL-safe tokens stored only as SHA-256 hashes (`token_hash`) in PostgreSQL; raw tokens are returned once on creation and never persisted.
- **Caregiver RBAC (`OWNER` / `VIEWER`)**: Added `require_caregiver_owner` dependency in `app/api/deps.py` to restrict destructive/sensitive mutations (revoking share links, managing Lost-ID cards, inviting/removing caregivers) to `OWNER` links while allowing `VIEWER` links read access.
- **Public Finder & Live Share Endpoints**: `/api/share/{token}` and `/api/id-card/{token}` expose minimal first-name/ICE-only data without authentication; `/api/id-card/{token}/found-report` rate-limits finder alerts to 3 per hour per patient to prevent spam.
- **Unified Timeline & 7-Day Report**: Aggregates alerts, check-ins, non-deleted voice messages, medication doses, and appointments into a single chronological feed (`GET /api/patients/{id}/timeline`), alongside a 7-day summary (`GET /api/patients/{id}/report`).
- **Frontend Panels & Public Routes**: Added `AppointmentsPanel`, `CheckInPanel`, `ShareLinkPanel`, `CaregiverCollaborationPanel`, `ActivityTimelinePanel`, `EmergencyContactsPanel` to `DashboardPage`; added pending check-in overlay & location ping fulfillment to `PatientHomePage`; registered public routes `/share/:token`, `/id-card/:token`, and `/caregiver-invitations/accept` in `App.jsx`.

## B8–B12: Android Sync/APK, E2E Verification, Security Audit & Final Regression
- **Capacitor Android Build (`B8`)**: Ran `npm --prefix frontend run build:android` (`vite build && cap sync android`, syncing all 14 Capacitor plugins) and compiled `frontend/android/app/build/outputs/apk/debug/app-debug.apk` (7.01 MB) via `gradlew.bat assembleDebug --no-daemon` with Temurin JDK 21 (`C:\Users\admin\AppData\Local\jdk-21\jdk-21.0.13.1+2`). Physical device/emulator runtime verification was not performed in this environment.
- **Security Audit (`B10`)**: Verified all patient-scoped B7 endpoints require `get_authorized_patient` (returning enumeration-safe `404`), owner-only mutations (share link revocation, Lost-ID card upsert/revocation, caregiver invitations/removals) enforce `require_caregiver_owner` (`403` for `VIEWER` role), and patient-portal endpoints derive identity strictly from `require_patient` JWT `sub`.
- **Final Regression (`B12`)**: Verified 172/172 frontend Vitest tests, 0 oxlint errors, clean Vite production build, 138/138 backend unit/security/B7 integration tests, and full backend E2E lifecycle test.
