# Risk Scoring Model

> **DISCLAIMER**: This system is a **technical monitoring tool**, not a medical device.
> Risk levels (NORMAL / WARNING / HIGH) reflect the number of independent technical
> signals currently active, **not** a medical diagnosis, clinical assessment, or
> safety guarantee. Always involve qualified medical professionals for patient care.

## Overview

The risk engine combines four independent, configurable signals into a single
numeric score, then maps that score to a three-level indicator.

```
SIGNAL                  WEIGHT (default)   Config env var
──────────────────────  ────────────────   ──────────────────────────────
OUTSIDE_SAFE_ZONE          +2              RISK_WEIGHT_OUTSIDE_SAFE_ZONE
ANOMALOUS_MOVEMENT         +2              RISK_WEIGHT_ANOMALOUS_MOVEMENT
STALE_LOCATION             +1              RISK_WEIGHT_STALE_LOCATION
FAR_FROM_KNOWN_PATTERN     +1              RISK_WEIGHT_FAR_FROM_CLUSTER

THRESHOLD_WARNING = 1      (RISK_THRESHOLD_WARNING)
THRESHOLD_HIGH    = 3      (RISK_THRESHOLD_HIGH)
```

### Level mapping

| Score | Level   |
|------:|---------|
| 0     | NORMAL  |
| 1–2   | WARNING |
| ≥ 3   | HIGH    |

## Signals

### 1 · OUTSIDE_SAFE_ZONE
Source: Haversine geofence evaluation (`app/services/geofence_service.py`).  
True when the latest known location is outside **every** active safe zone
(or no safe zones are defined — `NO_SAFE_ZONE` does not trigger this factor).

### 2 · ANOMALOUS_MOVEMENT
Source: Isolation Forest trained on the patient's own location history.  
True when the latest point's anomaly score exceeds the contamination
threshold (`ML_ISOLATION_FOREST_CONTAMINATION`, default 0.10).  
Only set when `ml_status = OK` (sufficient history).

### 3 · STALE_LOCATION
Source: tracking freshness (`app/services/tracking_service.py`).  
True when the latest location is older than `LOCATION_STALE_AFTER_SECONDS`
(default 120 s / 2 min). Does **not** require ML history.

### 4 · FAR_FROM_KNOWN_PATTERN
Source: K-Means distance from the nearest cluster centroid.  
True when `distance_to_centroid_m > ML_FAR_FROM_CLUSTER_METERS` (default 2000 m).  
Only set when `ml_status = OK`.

## Confidence

`confidence` (0–1) reflects how complete the input data was, **not** how
medically certain the assessment is.

| Condition                              | Base confidence |
|----------------------------------------|-----------------|
| ML status = INSUFFICIENT_DATA          | 0.30            |
| ML OK, locations = min_required        | 0.55            |
| ML OK, locations = 3 × min_required    | 0.85            |
| ML OK, between min and 3×              | interpolated    |
| OUTSIDE_SAFE_ZONE active               | +0.05 bonus     |

## ML Status

| Value              | Meaning                                              |
|--------------------|------------------------------------------------------|
| `OK`               | Enough history to run both ML models                |
| `INSUFFICIENT_DATA`| < `ML_MIN_LOCATIONS_REQUIRED` usable locations       |

## API Endpoints

| Method | Path                                  | Side effects              |
|--------|---------------------------------------|---------------------------|
| `GET`  | `/api/patients/{id}/risk`             | **None** — read-only      |
| `POST` | `/api/patients/{id}/risk/evaluate`    | Runs ML, persists, alerts |

The `GET` endpoint reconstructs the assessment from the last persisted
ML results (no DB writes, no new alerts). Call `POST /risk/evaluate` to
trigger a fresh full assessment.

## Hysteresis

`compute_risk` (called by `POST /risk/evaluate`) applies a cooldown:
if a `HIGH_RISK` alert was created for this patient within the last
`RISK_COOLDOWN_MINUTES` (default 15 min), alert generation is skipped
for that evaluation. ML results are still persisted so the data stays
current. This prevents alert storms on back-to-back polling ticks.

## Alerts Created

| Condition                    | Alert type           | Severity          |
|------------------------------|----------------------|-------------------|
| OUTSIDE_SAFE_ZONE active     | `GEOFENCE_EXIT`      | MEDIUM / HIGH*    |
| ANOMALOUS_MOVEMENT active    | `ANOMALOUS_MOVEMENT` | MEDIUM / HIGH*    |
| risk_level = HIGH            | `HIGH_RISK`          | HIGH              |

\* Severity escalates to HIGH when `risk_level = HIGH`.

Each alert type is **de-duplicated**: at most one ACTIVE or ACKNOWLEDGED
alert of each type exists per patient at any time. A new one is created
only after the previous one is resolved.

## Configuration Reference

All env vars read from `backend/.env` (see `backend/.env.example`):

```
ML_MIN_LOCATIONS_REQUIRED        = 10
ML_HISTORY_WINDOW_DAYS           = 30
ML_MAX_TRAINING_SAMPLES          = 2000
ML_KMEANS_CLUSTERS               = 3
ML_KMEANS_RANDOM_STATE           = 42
ML_ISOLATION_FOREST_CONTAMINATION= 0.1
ML_ISOLATION_FOREST_RANDOM_STATE = 42
ML_FAR_FROM_CLUSTER_METERS       = 2000
RISK_WEIGHT_OUTSIDE_SAFE_ZONE    = 2
RISK_WEIGHT_ANOMALOUS_MOVEMENT   = 2
RISK_WEIGHT_STALE_LOCATION       = 1
RISK_WEIGHT_FAR_FROM_CLUSTER     = 1
RISK_THRESHOLD_WARNING           = 1
RISK_THRESHOLD_HIGH              = 3
RISK_COOLDOWN_MINUTES            = 15
LOCATION_STALE_AFTER_SECONDS     = 120
```

