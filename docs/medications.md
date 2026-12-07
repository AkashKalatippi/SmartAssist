# Medication Reminders & Adherence Tracking

> [!IMPORTANT]
> **Non-Medical Disclaimer**: The medication reminder feature is strictly an assistive notification and adherence-logging tool. It does **NOT** provide medical advice, diagnosis, dosage recommendations, or pharmacological validation. Neither patients nor caregivers should alter treatment plans based on this system. Caregivers type all dosage text manually. All medication schedules must be configured strictly in accordance with guidance from qualified healthcare practitioners.

---

## 1. Overview & T5 Redesign

SmartAssist provides scheduled medication reminders designed for Alzheimer's patients and their caregivers.
Key capabilities implemented in T5:
- **Dedicated Medicines Tab**: Separate, structured "Medicines" panel on the caregiver dashboard with 4 sub-views:
  1. *Prescribed Medicines*: Comprehensive overview of all regimens with pause, resume, extend, and delete actions.
  2. *Today's Timeline*: Chronological list of today's doses with live status badges.
  3. *Upcoming 7 Days*: Projected dose schedule across the next 7 days.
  4. *Adherence & History*: Quantitative adherence metrics (% taken) and historical dose breakdown.
- **Dedicated Add Medicine Drawer / Wizard**:
  - Medicine name
  - Form selection: `tablet`, `capsule`, `syrup`, `injection`, `other`
  - Free-text dosage instructions typed by the caregiver (the app never suggests doses)
  - Clear meal instructions: `before_meal`, `after_meal`, `with_meal`, `empty_stomach`, `anytime`
  - Multiple reminder times per day (e.g. 08:00, 14:00, 20:00) with dynamic time row add/remove
  - Days of week selection (Mon-Sun chips or "Every day")
  - Validity modes: "Ongoing", "For N days", or "Until specific date"
  - Timezone awareness: Schedules are mapped using Python `zoneinfo.ZoneInfo` from the patient's local timezone to UTC
  - Custom reminder window before dose becomes MISSED (default 30 minutes, range 5-180m)
  - Configurable snooze settings: max snoozes (default 3) and snooze length (default 10m)
- **Patient Side Live Alarms & Modal**:
  - Patient home shows "Today's medicines" list and live countdown to the next upcoming dose.
  - When a dose becomes due, an assertive full-screen overlay triggers with:
    - High-contrast visual cards and large typography
    - Looping alarm sound using Web Audio API synthesis (pulsing alert tone) with a persistent Mute toggle
    - Looping device vibration (`navigator.vibrate([400, 200, 400])`)
    - Massive, accessible **"I TOOK MY MEDICINE"** and **"REMIND ME LATER"** action buttons
  - "Enable alarms & sound" gate banner unlocks audio autoplay permissions permanently on the device
  - Honest device limitations clearly communicated:
    - *Web Browser*: Looping sound and visual alarms operate when the browser tab is open.
    - *Locked Screen / Mobile*: Web Push notifications reach the device lock screen when installed.
    - *iOS / iPhone*: Requires "Add to Home Screen" (PWA) and permission grant for lock-screen push.
- **Missed Dose Detection & Caregiver Escalation**:
  - The scheduler background task ticks every 15 seconds, materializing doses and identifying overdue doses past `due_at + reminder_window_minutes`.
  - Overdue doses transition to `MISSED`, and a single `MEDICATION_MISSED` alert (`severity=MEDIUM`) is dispatched to caregivers with deduplication.

---

## 2. Dose Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> PENDING: Materialized by Scheduler
    PENDING --> DUE: Current Time >= Due Time
    DUE --> TAKEN: Patient clicks "I TOOK MY MEDICINE"
    DUE --> SNOOZED: Patient clicks "REMIND ME LATER" (up to max snoozes)
    SNOOZED --> DUE: Current Time >= Snoozed Until
    DUE --> SKIPPED: Caregiver/Patient explicitly skips
    DUE --> MISSED: Past Reminder Window (default 30 min)
    SNOOZED --> MISSED: Past (Snoozed Until + Reminder Window)
    TAKEN --> [*]
    SKIPPED --> [*]
    MISSED --> [*]: Emits MEDICATION_MISSED Alert to Caregivers
```

---

## 3. Database Schema (`alembic/versions/i4d5e6f7g8h9_expand_medications_and_schedules.py`)

### `medications` Table
- `id`: UUID (Primary Key)
- `patient_id`: UUID (Foreign Key to `patients.id`, cascade delete)
- `name`: VARCHAR(255) — Medication name
- `form`: VARCHAR(50) — `tablet`, `capsule`, `syrup`, `injection`, `other`
- `dosage_notes`: TEXT — Caregiver-entered dosage instructions
- `instructions`: VARCHAR(50) — `before_meal`, `after_meal`, `with_meal`, etc.
- `reminder_window_minutes`: INTEGER — Default 30 minutes
- `max_snoozes`: INTEGER — Default 3
- `snooze_duration_minutes`: INTEGER — Default 10 minutes
- `status`: VARCHAR(20) — `active`, `paused`, `completed`
- `is_active`: BOOLEAN — Active flag

### `medication_schedules` Table
- `id`: UUID (Primary Key)
- `medication_id`: UUID (Foreign Key to `medications.id`, cascade delete)
- `patient_id`: UUID (Foreign Key to `patients.id`, cascade delete)
- `time_of_day`: VARCHAR(5) — Local time "HH:MM" (e.g. "08:00")
- `days_of_week`: VARCHAR(50) — "ALL" or comma-separated days "MON,TUE,WED"
- `start_date`: DATE — Start date of regimen
- `end_date`: DATE | NULL — Optional end date of regimen
- `duration_days`: INTEGER | NULL — Derived or explicit duration
- `timezone`: VARCHAR(50) — Patient's timezone (e.g. "Asia/Kolkata", "UTC")
- `status`: VARCHAR(20) — `active`, `paused`, `completed`
- `is_active`: BOOLEAN — Active flag

### `medication_doses` Table
- `id`: UUID (Primary Key)
- `schedule_id`: UUID (Foreign Key to `medication_schedules.id`, cascade delete)
- `patient_id`: UUID (Foreign Key to `patients.id`, cascade delete)
- `due_at`: TIMESTAMPTZ — Accurate UTC timestamp of scheduled dose
- `status`: VARCHAR(20) — `pending`, `due`, `taken`, `snoozed`, `missed`, `skipped`
- `taken_at`: TIMESTAMPTZ | NULL — Confirmation timestamp
- `snoozed_until`: TIMESTAMPTZ | NULL — Snooze target timestamp
- `snooze_count`: INTEGER — Number of times snoozed

---

## 4. API Endpoints

### Caregiver Endpoints (Authenticated Caregiver with Link)
- `GET /api/patients/{patient_id}/medications` — List all medications and active schedules.
- `POST /api/patients/{patient_id}/medications` — Create medication with multi-time schedules, days of week, validity, and timezone.
- `POST /api/patients/{patient_id}/medications/{med_id}/pause` — Pause medication regimen.
- `POST /api/patients/{patient_id}/medications/{med_id}/resume` — Resume medication regimen.
- `POST /api/patients/{patient_id}/medications/{med_id}/extend` — Extend regimen end date by N days.
- `DELETE /api/patients/{patient_id}/medications/{med_id}` — Deactivate/delete medication regimen.
- `GET /api/patients/{patient_id}/medications/timeline/today` — Real-time timeline of today's doses.
- `GET /api/patients/{patient_id}/medications/timeline/upcoming` — Projected doses for upcoming 7 days.
- `GET /api/patients/{patient_id}/medications/adherence` — Adherence rate and dose status distribution.
- `POST /api/patients/{patient_id}/medications/dev-test-dose` — (Dev only) Generates a test dose due in 1 minute.

### Patient Portal Endpoints (Authenticated Patient Role)
- `GET /api/patient-portal/doses/today` — List and materialize today's doses for the patient.
- `POST /api/patient-portal/doses/{dose_id}/take` — Record dose as taken.
- `POST /api/patient-portal/doses/{dose_id}/snooze` — Snooze reminder by schedule's snooze duration.
- `POST /api/patient-portal/doses/{dose_id}/skip` — Mark dose as skipped.
