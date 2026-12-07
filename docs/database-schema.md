# Database Schema

Source of truth: `backend/app/models/` (SQLAlchemy). This document
describes what those models actually define — it is kept consistent
with the code, not a design aspiration.

## Primary key strategy

Every table uses a UUID (v4) surrogate primary key named `id`,
generated in Python (`uuid.uuid4()`, via `UUIDPrimaryKeyMixin` in
`app/db/mixins.py`) rather than by a database function. This was
chosen over auto-incrementing integers for two reasons: it requires
no Postgres extension and behaves identically across every table, and
it avoids exposing sequential, guessable IDs once these rows are
referenced in future API URLs (`/patients/{id}`, `/alerts/{id}`, ...)
— important given this schema holds patient location and safety data.

## Timestamp strategy

All timestamps are timezone-aware (`TIMESTAMP WITH TIME ZONE`) and
stored in UTC via Postgres's `now()`. Two different patterns are used
deliberately, not mixed within a table:

- **Mutable "current state" tables** (`users`, `patients`,
  `emergency_contacts`, `safe_zones`, `alerts`) have `created_at` and
  `updated_at`. `updated_at` is refreshed by SQLAlchemy on every
  `UPDATE` it issues (`onupdate=func.now()`).
- **Append-only event tables** (`locations`, `ml_results`,
  `notification_logs`) are never edited after insert, so they have no
  generic `updated_at`. Instead they carry their own specific
  timestamp(s) that describe what actually happened: `locations.timestamp`
  is when the GPS fix was captured (not necessarily the same instant
  the row was inserted), `alerts.occurred_at` is when the triggering
  observation happened (distinct from `alerts.created_at`, when the
  alert row itself was inserted), `ml_results.processed_at` is when
  the ML pipeline ran, and `notification_logs` has `sent_at` /
  `delivered_at` plus its own `created_at` for the attempt record.

## Tables

### users

Authenticated caregivers/authorized dashboard users. **Not** the
monitored patient — a patient never has a row here.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| name | varchar(150) | required |
| email | varchar(255) | required, unique, indexed |
| password_hash | varchar(255) | hash only; hashing implemented in the auth phase |
| phone | varchar(30) | optional |
| role | enum(`ADMIN`, `CAREGIVER`) | small, stable set |
| is_active | boolean | default true |
| created_at, updated_at | timestamptz | |

### patients

The monitored person. Not an authenticated user — no password, no
login. `date_of_birth` (not a stored "age") is the source of truth;
age is computed when needed rather than persisted, since a persisted
age would silently go stale.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| name | varchar(150) | required |
| date_of_birth | date | optional |
| gender | varchar(20) | free text — kept flexible, not a fixed enum |
| phone | varchar(30) | optional |
| address | text | optional |
| medical_notes | text | optional; deliberately a single free-text field, not a detailed medical record — this system tracks location/safety, not health |
| photo_url | varchar(500) | a reference/URL, never binary image data |
| status | enum(`ACTIVE`, `INACTIVE`, `ARCHIVED`) | |
| created_at, updated_at | timestamptz | |

### patient_caregivers

Many-to-many assignment between `users` and `patients`. A user may be
assigned to many patients; a patient may have many caregivers.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK (surrogate, for consistency with every other table) |
| user_id | UUID | FK → users.id, ON DELETE CASCADE, indexed |
| patient_id | UUID | FK → patients.id, ON DELETE CASCADE, indexed |
| assigned_at | timestamptz | defaults to now() |
| is_active | boolean | default true |

**Unique constraint** `uq_patient_caregivers_user_patient (user_id, patient_id)`
prevents duplicate assignments — enforced by Postgres, verified by
`tests/integration/test_schema.py::test_duplicate_patient_caregiver_assignment_is_rejected`
against a real database, not just assumed from the model.

### emergency_contacts

People to contact regarding a patient. A patient may have several,
ordered by `priority`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| patient_id | UUID | FK → patients.id, ON DELETE CASCADE, indexed |
| contact_name | varchar(150) | required |
| relationship_to_patient | varchar(50) | free text (open-ended set, not an enum) |
| phone | varchar(30) | required |
| email | varchar(255) | optional |
| priority | integer | optional ordering |
| is_active | boolean | default true |
| created_at | timestamptz | |

### locations

Raw GPS history for a patient. Append-only.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| patient_id | UUID | FK → patients.id, ON DELETE RESTRICT |
| latitude, longitude | numeric(9,6) | NUMERIC, not FLOAT — avoids floating-point rounding error; 6 decimal places ≈ 0.11m precision |
| accuracy | numeric(7,2) | GPS accuracy in meters; nullable |
| altitude | numeric(7,2) | optional |
| speed | numeric(6,2) | optional |
| heading | numeric(5,2) | optional |
| timestamp | timestamptz | when the GPS fix was captured, required |

**Index** `ix_locations_patient_timestamp (patient_id, timestamp)` —
covers both "history for this patient" and "history for this patient
in this time range" queries. No separate single-column index on
`patient_id` — it's the leading column of this composite index, so it
already covers patient-only lookups.

### safe_zones

Caregiver-defined geographic boundaries. Stored as a center point plus
a radius; Google Maps is only the UI used to pick that point (search
address, drag marker) — what's stored is always plain coordinates,
never a textual address.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| patient_id | UUID | FK → patients.id, ON DELETE RESTRICT, indexed |
| name | varchar(150) | required |
| latitude, longitude | numeric(9,6) | |
| radius_meters | numeric(9,2) | `CHECK (radius_meters > 0)` |
| is_active | boolean | default true |
| created_at, updated_at | timestamptz | |

### alerts

System-generated alerts. Lifecycle: `ACTIVE` → `ACKNOWLEDGED` →
`RESOLVED`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| patient_id | UUID | FK → patients.id, ON DELETE RESTRICT |
| alert_type | varchar(50) | **plain string, not an enum** — the set of alert types is expected to grow as risk-detection logic evolves; a Postgres enum would need a migration per new value |
| severity | enum(`LOW`, `MEDIUM`, `HIGH`) | fixed, small set |
| reason | text | optional |
| latitude, longitude | numeric(9,6) | optional |
| occurred_at | timestamptz | time of the triggering observation |
| related_risk_event | varchar(255) | free-text reference only — no `risk_events` table exists yet (Risk Detection Engine is a later phase); not a foreign key |
| status | enum(`ACTIVE`, `ACKNOWLEDGED`, `RESOLVED`) | fixed lifecycle |
| created_at, updated_at | timestamptz | |

**Indexes:** `ix_alerts_patient_status (patient_id, status)` and
`ix_alerts_patient_occurred_at (patient_id, occurred_at)`.

### ml_results

Output of one ML pipeline run. Append-only.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| patient_id | UUID | FK → patients.id, ON DELETE RESTRICT |
| location_id | UUID | FK → locations.id, ON DELETE **SET NULL**, nullable, indexed — if a raw location row is ever pruned by a future retention policy, the ML result it produced can still remain |
| algorithm | enum(`KMEANS`, `ISOLATION_FOREST`) | only two algorithms exist in this design |
| cluster_id | integer | K-Means output only; null for Isolation Forest rows |
| is_anomaly | boolean | Isolation Forest output only; null for K-Means rows |
| anomaly_score | numeric(8,5) | Isolation Forest output only |
| distance_value | numeric(12,6) | generic distance/similarity (e.g. distance to a K-Means centroid); meaning depends on `algorithm` |
| model_version | varchar(50) | required |
| processed_at | timestamptz | required |

A row never means "this cluster/score is definitively normal or
dangerous" — that interpretation belongs to the Risk Detection Engine
(a later phase), not to this table. **Index**
`ix_ml_results_patient_processed_at (patient_id, processed_at)`.

### notification_logs

One record per notification attempt for an alert. Each retry is a new
row (append-only log), not an update to a prior attempt.

| Column | Type | Notes |
|---|---|---|
| id | UUID | PK |
| alert_id | UUID | FK → alerts.id, ON DELETE RESTRICT, indexed |
| patient_id | UUID | FK → patients.id, ON DELETE RESTRICT, indexed — redundant with `alert.patient_id`, kept directly here so "all notifications for this patient" can be queried without a join, for the caregiver dashboard |
| recipient | varchar(255) | required |
| channel | enum(`DASHBOARD`, `EMAIL`, `SMS`) | |
| message | text | required |
| status | enum(`PENDING`, `SENT`, `DELIVERED`, `FAILED`) | |
| sent_at, delivered_at | timestamptz | optional |
| failure_reason | text | optional |
| created_at | timestamptz | |

## Relationships

```
User (1) ──< PatientCaregiver >── (1) Patient
                                        │
                                        ├──< EmergencyContact
                                        ├──< Location ──< MLResult (nullable FK)
                                        ├──< SafeZone
                                        ├──< Alert ──< NotificationLog
                                        └──< MLResult
```

`NotificationLog.patient` is a plain many-to-one with no reverse
collection declared on `Patient` — avoiding an unnecessary
bidirectional relationship for a table already reachable via
`alert.patient`.

## Deletion / cascade strategy

Every foreign key sets an explicit `ON DELETE` behavior — nothing
relies on the database default:

| Relationship | ON DELETE | Why |
|---|---|---|
| `patient_caregivers.user_id` → `users.id` | CASCADE | Removing a user removes only the assignment link rows, never the patient's own data |
| `patient_caregivers.patient_id` → `patients.id` | CASCADE | Same — only removes link rows |
| `emergency_contacts.patient_id` → `patients.id` | CASCADE | Contacts have no independent value once the patient is gone |
| `locations.patient_id` → `patients.id` | RESTRICT | Historical GPS data must never disappear silently |
| `safe_zones.patient_id` → `patients.id` | RESTRICT | Avoid silent loss of configuration/history |
| `alerts.patient_id` → `patients.id` | RESTRICT | Historical safety events must never disappear silently |
| `ml_results.patient_id` → `patients.id` | RESTRICT | Historical ML output is an audit trail |
| `ml_results.location_id` → `locations.id` | SET NULL | Nullable FK; an ML result can outlive the specific location row that produced it |
| `notification_logs.alert_id` → `alerts.id` | RESTRICT | Notification history must never disappear silently |
| `notification_logs.patient_id` → `patients.id` | RESTRICT | Same |

Every corresponding SQLAlchemy `relationship()` sets
`passive_deletes=True`, so the ORM never tries to null out or delete
child rows itself before a parent delete — the database's `ON DELETE`
clause is always the single source of truth for deletion behavior, in
one place, not duplicated between the ORM and the schema.

In practice, this means a `Patient` with any location/alert/ML/safe-zone
history **cannot** be deleted at all (RESTRICT blocks it) — an
intentional safeguard given this system's whole purpose is not to
lose that history.

## Enums vs. plain strings

A DB-native Postgres enum is used only for small, fixed sets that are
part of this design's core lifecycle (`user.role`, `patient.status`,
`alert.severity`, `alert.status`, `ml_result.algorithm`,
`notification_log.channel`, `notification_log.status`). `alert_type`
and `patient.gender` are plain strings instead, because those sets are
expected to evolve independently of a schema migration.

## Migration strategy

Alembic (`backend/alembic/`) is the only way schema changes reach
Neon. `alembic/env.py` imports `app.models` so `Base.metadata` always
reflects every model, then diffs that metadata against the live
database to autogenerate a migration — nothing is hand-written into a
migration beyond what autogenerate produced, except one addition:
Postgres native ENUM types are not dropped automatically when the
table using them is dropped (autogenerate has no way to know a type is
now unused), so each migration's `downgrade()` explicitly drops the
ENUM types it created, verified by an actual upgrade → downgrade →
upgrade cycle against Neon.

First migration: `3bc0caa42c67_create_initial_application_schema.py`
— creates all nine tables above.
