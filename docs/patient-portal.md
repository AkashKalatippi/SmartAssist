# Patient Portal & Role Isolation Architecture

## Overview
The Smart Lost-Person Assistance System includes a dedicated, strictly isolated **Patient Portal** and a minimal **`PATIENT`** role. 

This gives monitored patients a calm, accessible interface to:
1. View their assigned safe area(s) and distance to safe zone boundaries.
2. Share live GPS location from their own device with explicit consent.
3. Receive gentle warnings and haptic vibration feedback if leaving their safe zone.
4. Access their caregiver and emergency contact details with direct "Call Contact" links.

---

## Role Isolation & Security Model

The system enforces strict role-based access control (RBAC):

1. **Role Definition**:
   - `UserRole.CAREGIVER` (can manage patients, zones, view tracking history, acknowledge alerts).
   - `UserRole.PATIENT` (read-mostly access to their own profile, status, and device location reporting).
   - `UserRole.ADMIN`.

2. **Isolated Login Endpoints**:
   - Caregivers log in at `/api/auth/login`. Supplying credentials of a `PATIENT` account returns `401 Unauthorized`.
   - Patients log in at `/api/auth/patient/login`. Supplying credentials of a caregiver or admin account returns `401 Unauthorized`.
   - Public registration (`/api/auth/register`) only permits caregiver self-registration. Public creation of `PATIENT` or `ADMIN` roles is rejected.

3. **Dependency Protection (`require_patient`)**:
   - All `/api/patient-portal/*` endpoints use `require_patient`.
   - The patient identity is derived **strictly from the verified JWT payload** (`token.sub -> users.id -> patients.user_id`).
   - Clients cannot supply arbitrary `patient_id` parameters to inspect another patient's data.
   - Any token with role other than `PATIENT` (such as a caregiver token) is rejected with `403 Forbidden`.
   - Conversely, standard caregiver endpoints (`/api/patients/*`) use `get_current_user` which rejects tokens with `role == PATIENT`.

4. **Credential Isolation & Display Policy**:
   - When a caregiver creates a patient account (via `/api/patients/with-account`), a one-time credential response is returned containing the initial plaintext password.
   - Passwords are encrypted exclusively using Argon2 (`pwd_context.hash()`).
   - The backend never stores, logs, or returns the plaintext password again.
   - If a patient forgets their password, the caregiver can trigger `/api/patients/{id}/reset-password`, generating a fresh one-time password viewable once.

---

## Patient Portal Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/auth/patient/login` | Authenticates patient users, issues JWT with `role=PATIENT`. |
| `GET` | `/api/patient-portal/me` | Returns patient name, email, safe zones, emergency contacts, and caregiver names. |
| `GET` | `/api/patient-portal/status` | Returns geofence containment (`INSIDE` / `OUTSIDE`), distance to boundary, and last seen timestamp. |
| `POST` | `/api/patient-portal/location` | Ingests GPS telemetry directly from patient device with full validation and immediate event-driven geofence evaluation. |

---

## Frontend Patient Pages

- **`/patient/login`**: Calm, accessible login page tailored with large controls and high contrast.
- **`/patient/home`**:
  - Live status card with color-coded alerts (`SAFE` in teal vs `OUTSIDE SAFE AREA` in bright rose).
  - Geofence circle on an interactive Leaflet OpenStreetMap.
  - One-tap "Share My Location" using `navigator.geolocation.watchPosition` with client-side throttling (5s / significant motion).
  - Web vibration feedback (`navigator.vibrate([300, 200, 300])`) when outside safe zone (with mute toggle).
  - Emergency contact speed-dial cards.
  - Prominent non-medical assistance disclaimer.
