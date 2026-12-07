# SOS Emergency Distress System

> [!CAUTION]
> **Emergency Response Disclaimer**: SmartAssist is an automated technical alert dispatch tool and **does NOT** replace or automatically summon municipal emergency response services (112, 911, ambulance, police, or fire department). In any life-threatening or medical emergency, individuals and caregivers must contact professional emergency services immediately.

---

## 1. Overview

The SOS feature provides Alzheimer's patients with an accessible, high-contrast emergency distress signal accessible via the Patient Portal.
Key safeguards:
1. **False Alarm Grace Window (Client-Side Authority)**: Includes a tactile 10-second countdown with a prominent "CANCEL (False Alarm)" button and audio chime. Cancelling during countdown resets state locally with zero network dispatch, preventing spurious caregiver panic.
2. **Immediate GPS Pinning**: The patient's exact coordinates at the moment of trigger are attached to the SOS event and critical alert.
3. **Critical Alert Dispatch**: When dispatched, the system immediately registers an `Alert` with `CRITICAL` severity and notifies all linked caregivers.
4. **Post-Dispatch Self-Cancellation ("I'm OK — Cancel SOS")**: If the patient recovers or confirms safety after dispatch, they can tap "I'm OK — Cancel SOS" to immediately cancel the emergency, automatically resolve the active `SOS` alert, emit an informational `SOS_CANCELLED` audit alert (`LOW` severity), and notify caregivers.
5. **Caregiver Emergency Banner & Resolution**: Caregivers receive a persistent top-of-screen emergency banner with audio chime, live battery %, map focus, and instant acknowledge/resolve controls.

---

## 2. Event Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> COUNTDOWN: Patient presses "Trigger SOS"
    COUNTDOWN --> [*]: Patient presses "Cancel (False Alarm)" (Zero Network Dispatch)
    COUNTDOWN --> ACTIVE: 10s Countdown Expires or "Send Immediately"
    ACTIVE --> CANCELLED: Patient taps "I'm OK — Cancel SOS"
    ACTIVE --> RESOLVED: Caregiver resolves emergency (via banner or SOS panel)
    CANCELLED --> [*]: Resolves SOS Alert & logs SOS_CANCELLED (LOW severity audit)
    RESOLVED --> [*]: Resolves CRITICAL SOS Alert & SOSEvent
```

- **`active`**: Distress signal is live. A `CRITICAL` alert is active and displayed with highest visual priority on the caregiver dashboard.
- **`cancelled`**: The patient cancelled the event ("I'm OK"). Resolves the active `SOS` alert and creates a `LOW` severity `SOS_CANCELLED` log to inform caregivers that the patient is safe.
- **`resolved`**: An authorized caregiver evaluated the situation and marked the emergency event as resolved.

---

## 3. Database Schema

Stored in table **`sos_events`**:

- `id`: UUID (Primary Key)
- `patient_id`: UUID (Foreign Key to `patients.id`, `ondelete="RESTRICT"`)
- `status`: VARCHAR(20) — `active` | `cancelled` | `resolved`
- `latitude`: NUMERIC(9, 6) | NULL — Patient latitude when triggered
- `longitude`: NUMERIC(9, 6) | NULL — Patient longitude when triggered
- `triggered_at`: TIMESTAMPTZ — Trigger timestamp
- `cancelled_at`: TIMESTAMPTZ | NULL — Cancellation timestamp
- `resolved_at`: TIMESTAMPTZ | NULL — Resolution timestamp
- `cancel_deadline`: TIMESTAMPTZ | NULL — Cancellation cutoff metadata
- `created_at`: TIMESTAMPTZ
- `updated_at`: TIMESTAMPTZ

Indexes:
- `ix_sos_events_patient_id` on `(patient_id)`
- `ix_sos_events_patient_status` on `(patient_id, status)`

---

## 4. API Endpoints

### Patient Portal (`/api/patient-portal/sos`)
- `GET /api/patient-portal/sos/active` — Check if an SOS is currently active for the authenticated patient.
- `POST /api/patient-portal/sos` — Trigger SOS dispatch. Accepts optional `{ "latitude": float, "longitude": float }`.
- `POST /api/patient-portal/sos/cancel` — Cancel active SOS post-dispatch ("I'm OK — Cancel SOS"). Flips status to `cancelled`, resolves the `SOS` alert, logs `SOS_CANCELLED`, and returns 200 OK. Returns 404 if no active SOS event exists.

### Caregiver Portal (`/api/patients/{patient_id}/sos`)
- `GET /api/patients/{patient_id}/sos` — List recent SOS events (newest first).
- `POST /api/patients/{patient_id}/sos/{sos_id}/resolve` — Mark an active SOS event as resolved (automatically resolves the corresponding `SOS` alert in the database).
