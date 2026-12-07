# Machine Learning & Risk Detection (Final Completion Phase)

## Architecture

```
Caregiver Browser
  → caregiver JWT
    → selects a patient
      → GET /api/patients/{id}/risk
        → locations (last ML_HISTORY_WINDOW_DAYS, up to ML_MAX_TRAINING_SAMPLES)
          → ml_preprocessing.prepare_features (clean, order, impute)
            → kmeans_service.run_kmeans        (movement pattern)
            → isolation_forest_service.run_isolation_forest (anomaly)
        → geofence_service.evaluate_geofence (Phase 9, unchanged)
        → tracking_service.get_tracking_status (Phase 7, unchanged)
          → risk_detection_service: weighted score → NORMAL/WARNING/HIGH
            → ml_results (persisted, idempotent per location)
            → alert_service (de-duplicated alert creation)
              → notification_service (dashboard notification log)
```

One endpoint, not four. The caregiver dashboard always needs ML
status, geofence status, tracking freshness, and the resulting risk
level together — splitting these into separate K-Means/Isolation-
Forest/risk-score endpoints would mean multiple round trips and
re-running the same location query more than once, for no benefit.
This mirrors the same "one combined endpoint" reasoning documented in
docs/real-time-tracking.md for Phase 7.

## The `locations`, `ml_results`, `alerts`, and `notification_logs` tables needed no changes

All four tables (plus `emergency_contacts`) were already fully
designed and migrated in the original Phase 3 schema — confirmed by
inspecting both the SQLAlchemy models and the live Neon database
directly before writing any code here. **No Alembic migration was
created for this phase.** The ML/risk/alert/notification layer is
entirely new API, service, and ML code sitting on top of an
already-complete data model.

## ML preprocessing (`app/services/ml_preprocessing.py`)

Shared by both algorithms, so "what counts as clean, usable location
history" is defined exactly once:

- Drops exact `(latitude, longitude, timestamp)` duplicates.
- Sorts chronologically ascending.
- Imputes nullable optional fields (`speed`, `heading`, `accuracy`)
  with that column's own median — never a fabricated reading. A
  column that is null for every remaining row imputes to `0.0` (no
  median exists), a neutral placeholder, not a claimed observation.
- Drops any row still containing NaN/Infinity after imputation
  (defensive — the database's own constraints should already prevent
  this, but ML input is never trusted blindly).
- Raises `InsufficientDataError` if fewer than `ML_MIN_LOCATIONS_REQUIRED`
  usable rows remain. The API never proceeds with too little data to
  mean anything; it reports `ml_status = "INSUFFICIENT_DATA"` instead
  — a normal, explicit state, never an HTTP error, matching this
  project's established pattern (`NEVER_REPORTED`, `NO_LOCATION`,
  `NO_SAFE_ZONE`).

## K-Means (`app/services/kmeans_service.py`)

**Purpose:** identify a patient's common, recurring movement/location
patterns. Exploratory pattern information only — it never by itself
decides that a patient is lost, at risk, or safe.

- Configurable cluster count (`ML_KMEANS_CLUSTERS`, default 3) and a
  fixed `random_state` (`ML_KMEANS_RANDOM_STATE`, default 42) — the
  same input always produces the same clusters, which is what makes
  this testable and explainable rather than a black box.
- If a patient has fewer usable locations than the configured cluster
  count, the cluster count is clamped down to the sample count (never
  raises — scikit-learn cannot fit more clusters than there are
  points).
- Clustering runs directly on raw latitude/longitude degrees, treating
  them as locally Euclidean — a standard, documented simplification at
  the scale this project operates at (a single patient's day-to-day
  movement area, never a whole country). This is never used as the
  authoritative distance calculation; that remains the Haversine
  formula in `app/services/geo.py` (see docs/geofencing-safe-zones.md)
  — degrees-as-Euclidean is only used to group points into clusters,
  and the **real** Haversine distance is what's reported and persisted.
- **Distance is measured from the DOMINANT cluster's centroid — never
  from a point's own assigned cluster.** The dominant cluster is
  simply the one with the most points, treated as the patient's
  usual/main movement area. This matters because K-Means often
  isolates a clear, genuine outlier into its own small (sometimes
  singleton) cluster — and a singleton cluster's centroid IS the point
  itself, so "distance to its own centroid" would trivially be ~0,
  making the clearest possible anomalies undetectable. Measuring
  against the dominant cluster instead answers the question this
  signal is actually meant to answer: "how far is this point from
  where this patient normally is." (Caught and fixed during automated
  testing — `test_clear_movement_anomaly_is_flagged_and_creates_alerts`
  initially failed exactly this way.)
- `far_from_known_pattern` (an additional risk signal, distinct from
  Isolation Forest's own anomaly flag): true when the current
  location's distance to the dominant cluster's centroid exceeds
  `ML_FAR_FROM_CLUSTER_METERS` (default 2000m).

## Isolation Forest (`app/services/isolation_forest_service.py`)

**Purpose:** flag a location observation that looks statistically
unusual compared with the patient's own recent movement (latitude,
longitude, speed, heading, accuracy taken together) — a learned notion
of "unlike anything else in this patient's recent history," not a
fixed rule like "too far from home."

- Configurable `contamination` (`ML_ISOLATION_FOREST_CONTAMINATION`,
  default 0.1) and a fixed `random_state`
  (`ML_ISOLATION_FOREST_RANDOM_STATE`, default 42).
- `anomaly_score` is scikit-learn's own `score_samples` output
  (lower/more negative = more anomalous), stored as-is in
  `ml_results.anomaly_score` — never remapped to an arbitrary 0–1
  scale, which would add a transformation with no analytical benefit.
- Shares the same `InsufficientDataError` minimum-data guard as
  K-Means — both need enough historical points to learn a meaningful
  pattern; there is no separate, lower threshold for one algorithm.

## Only the current location is classified — and persisted

Every location within the training window feeds the models, but only
the **latest** location's own cluster assignment and anomaly
classification are ever reported as "current," and only that one
location's `ml_results` row is ever inserted per algorithm per
evaluation. Persistence is idempotent: re-evaluating risk for a
patient whose newest location hasn't changed since the last
evaluation (e.g. back-to-back poll ticks with no new GPS report yet)
never inserts a duplicate `ml_results` row for it
(`_persist_ml_result_if_new`, checked directly by
`test_ml_result_persisted_once_per_location`).

## Risk scoring (`app/services/risk_detection_service.py`)

A simple, documented, deterministic point system — **never** a medical
judgment:

| Signal | Weight (config key, default) | True when |
|---|---|---|
| Outside every active safe zone | `RISK_WEIGHT_OUTSIDE_SAFE_ZONE` (2) | `geofence_status == OUTSIDE` |
| Anomalous movement | `RISK_WEIGHT_ANOMALOUS_MOVEMENT` (2) | Isolation Forest flags the current location |
| Stale location | `RISK_WEIGHT_STALE_LOCATION` (1) | `tracking_status == STALE` |
| Far from known pattern | `RISK_WEIGHT_FAR_FROM_CLUSTER` (1) | distance to own K-Means centroid > `ML_FAR_FROM_CLUSTER_METERS` |

The weights sum to a `risk_score`, compared against two thresholds
(`RISK_THRESHOLD_WARNING`=1, `RISK_THRESHOLD_HIGH`=3) to produce
`NORMAL` / `WARNING` / `HIGH`. `NEVER_REPORTED` and `NO_LOCATION` /
`NO_SAFE_ZONE` contribute **zero** — an absence of data is never
treated as a risk signal, consistent with every other phase's
handling of "no data yet."

## Alert generation and de-duplication (`app/services/alert_service.py`)

Three independently-gated alert types (`alert_type` is a free string,
not a DB enum — see `app/models/alert.py`'s own docstring on why):

- `GEOFENCE_EXIT` — when `OUTSIDE_SAFE_ZONE` is an active risk factor.
- `ANOMALOUS_MOVEMENT` — when Isolation Forest flags the current
  location.
- `HIGH_RISK` — when the composite `risk_level` is `HIGH`, regardless
  of which individual signals contributed.

**De-duplication:** before creating an alert of a given type, the
engine checks for an existing `ACTIVE` or `ACKNOWLEDGED` alert of that
exact type for the patient; if one exists, no new alert is created.
The same unchanging condition therefore never spams a new alert on
every poll tick — a new one is only created once the previous one has
been explicitly `RESOLVED` by a caregiver (or never existed).
Severity is `HIGH` for `HIGH_RISK` always, and `HIGH`/`MEDIUM` for the
other two depending on the current composite risk level.

**Status transitions** (`PATCH /api/patients/{id}/alerts/{alert_id}`):
`ACTIVE → ACKNOWLEDGED/RESOLVED`, `ACKNOWLEDGED → RESOLVED` only.
`RESOLVED` is terminal; re-opening an alert or setting it back to
`ACTIVE` via the API is rejected with `422`. `ACTIVE` is set
exclusively by the system when an alert is first created — never by a
caregiver request.

## Notifications (see docs/notifications.md)

Every alert generates one `notification_logs` row per caregiver
currently assigned to the patient, `channel = DASHBOARD`, immediately
`DELIVERED` — appearing in the dashboard notification list genuinely
is the delivery for that channel.

## Hospital finder (see docs/hospital-finder.md)

Uses the patient's latest authorized location as the search origin via
the Google Places API — entirely independent of the risk-scoring
signals above (a caregiver can search for nearby hospitals regardless
of the current risk level).

## API

`GET /api/patients/{patient_id}/risk` — caregiver-protected
(`get_authorized_patient`), same authorization/enumeration-safety as
every other patient-scoped endpoint. Response:

```json
{
  "patient_id": "...",
  "ml_status": "OK",
  "ml_locations_used": 14,
  "ml_min_locations_required": 10,
  "kmeans": {
    "cluster_id": 1,
    "cluster_count": 3,
    "distance_to_centroid_meters": 42.7,
    "far_from_known_pattern": false
  },
  "isolation_forest": { "is_anomaly": false, "anomaly_score": -0.38 },
  "geofence_status": "INSIDE",
  "tracking_status": "ACTIVE",
  "risk_level": "NORMAL",
  "risk_score": 0,
  "risk_factors": [],
  "new_alerts": [],
  "evaluated_at": "2026-09-28T10:00:00Z"
}
```

`kmeans`/`isolation_forest` are both `null` when `ml_status` is
`INSUFFICIENT_DATA` — never a fabricated result.

## Frontend polling

The risk assessment is fetched on the **same** existing polling
interval used since Phase 7 (`REFRESH_INTERVAL_MS`) — no second
`setInterval` was introduced. Alerts and notifications are refreshed
on that same tick too, since a new risk evaluation is exactly when a
new alert could have just been created.

## What this phase deliberately does not do

- No medical diagnosis, and no claim of certainty that a patient is
  actually lost, in danger, or safe — `risk_level` is a technical
  summary of configured signals only.
- K-Means never independently decides anything; it contributes at
  most one weighted point (`far_from_known_pattern`) to the score.
- No background worker, scheduler, or message queue — risk is
  evaluated synchronously, on request, exactly like every other
  read endpoint in this project.
- No retraining/model-persistence-to-disk — each evaluation fits a
  fresh model from the current location window; this is fast enough
  at this project's scale.
