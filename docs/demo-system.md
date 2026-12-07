# Demo Data System & GPS Simulator

## Overview
To facilitate development, manual testing, and user demonstrations without requiring real hardware trackers, the platform includes a **Demo System** with automated GPS simulation.

> **CRITICAL NOTE**: Demo features are restricted exclusively to development environments. In production (`ENVIRONMENT != "development"`), all demo endpoints return HTTP 403 Forbidden.

---

## Capabilities

### 1. Seed Demo Patients
- **Endpoint**: `POST /api/demo/seed`
- **CLI Script**: `python backend/scripts/seed_demo.py seed`
- Creates 5 realistic demo patients assigned to the active caregiver:
  1. **Aarav Sharma (Demo)**: Stays safely inside home zone (Green marker).
  2. **Diya Patel (Demo)**: Currently drifting outside safe zone boundary (Red pulsing marker, triggers Geofence Exit Alert).
  3. **Vikram Reddy (Demo)**: Reports stale telemetry (> 120s ago, Amber marker).
  4. **Ananya Iyer (Demo)**: Has not reported location yet (Gray marker).
  5. **Rohan Gupta (Demo)**: Active movement pattern within a large perimeter.
- Generates corresponding user login accounts, credentials, primary safe zones (centered around configurable coordinates `DEMO_CENTER_LAT`, `DEMO_CENTER_LNG`), and emergency contacts.
- Flagged with database column `is_demo = True`.

### 2. Live GPS Simulator
- **Endpoint**: `POST /api/demo/simulate-gps`
- **CLI Script**: `python backend/scripts/seed_demo.py simulate`
- Ingests simulated movement ticks via the **production telemetry code path**:
  - Validates coordinates and timestamps.
  - Updates latest location cache and writes location history.
  - Automatically evaluates geofence containment and raises event-driven alerts upon zone exit.

### 3. Clear Demo Data
- **Endpoint**: `DELETE /api/demo/remove`
- **CLI Script**: `python backend/scripts/seed_demo.py clean`
- Cleanly purges only records with `is_demo == True` and their associated dependent records (safe zones, locations, alerts, credentials, emergency contacts). Real patient records remain completely untouched.

---

## Configuration

In `backend/.env`:
```ini
ENVIRONMENT=development
DEMO_CENTER_LAT=12.9716
DEMO_CENTER_LNG=77.5946
DEMO_DEFAULT_PASSWORD=DemoPatient@123
```
