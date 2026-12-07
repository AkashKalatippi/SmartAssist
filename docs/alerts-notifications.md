# Alerts & Notification Center Architecture (T6)

## 1. Overview & Root Cause Analysis

### The "View Alert Shows Nothing" Bug
Before Milestone T6, the caregiver dashboard suffered from multiple mismatches:
1. **Alert Type Discrepancy**: The dashboard banner checked for `alert_type === 'GEOFENCE_EXIT'`, whereas the risk detection and geofence services created `LEFT_SAFE_ZONE`.
2. **Tab Redirection Only**: Clicking "View Alerts" merely switched the active tab to `alerts` without selecting, scrolling to, or presenting the specific triggering alert.
3. **Unstyled List View**: The legacy `AlertsPanel` was an unstyled `<ul>` without filtering, searching, evidence display, or geographical mapping.

### Solution & Improvements
- **Unified Constants & Normalization (`frontend/src/lib/alerts.js`)**: Both `LEFT_SAFE_ZONE` and `GEOFENCE_EXIT` (as well as `ABNORMAL_MOVEMENT` and `ANOMALOUS_MOVEMENT`) are normalized to standard canonical types. The backend `alert_service.py` similarly queries all known aliases to eliminate duplication or missed lookups.
- **Alert Detail Drawer (`frontend/src/components/AlertDetailDrawer.jsx`)**: Clicking "View Alert" or any alert card opens an interactive slide-over drawer detailing:
  - Severity chip (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`)
  - Status chip (`ACTIVE`, `ACKNOWLEDGED`, `RESOLVED`)
  - Human-friendly alert title and plain-language reason
  - Event timestamps: both formatted local time and relative time ("5 mins ago")
  - Evidence section: latitude/longitude, distance from safe zone, speed, battery level
  - Mini Leaflet map visualizing the exact incident coordinates, with quick external links to Google Maps and OpenStreetMap
  - Immediate action buttons: *Acknowledge Alert*, *Resolve Alert*, and *Call Emergency Contact* (`tel:` link).
- **Notification Center (`frontend/src/components/NotificationCenter.jsx`)**:
  - Replaces raw bell icon with an interactive notification dropdown.
  - Live unread count badge.
  - Sound chime toggle for high-priority alerts synthesized via the Web Audio API.
  - "Mark all read" functionality persisted across sessions via `localStorage`.
  - Deep-links directly to the relevant alert detail drawer upon clicking.
  - Floating emergency toasts for incoming `HIGH` and `CRITICAL` alerts.
- **Notification Audit Logs Tab (`frontend/src/components/NotificationsPanel.jsx`)**:
  - Structured, readable table of all notification dispatches.
  - Filters by Channel (`DASHBOARD`, `WEB_PUSH`, `EMAIL`, `SMS`) and Status (`DELIVERED`, `SENT`, `FAILED`).
  - Clear "Logged only (In-app)" badge for dashboard notifications adhering to honesty guidelines (no fake SMS/email delivery claims).
  - Clean pagination controls.

---

## 2. Shared Alert Constants & Severities

| Canonical Type | Supported Aliases | Default Severity | User-Facing Title |
| :--- | :--- | :--- | :--- |
| `LEFT_SAFE_ZONE` | `GEOFENCE_EXIT` | `HIGH` | Safe Zone Breach |
| `ABNORMAL_MOVEMENT` | `ANOMALOUS_MOVEMENT` | `MEDIUM` | Abnormal Movement |
| `HIGH_RISK` | - | `HIGH` | High Overall Risk |
| `LOCATION_UPDATES_STOPPED` | - | `HIGH` | Location Updates Stopped |
| `UPDATES_RESUMED` | - | `LOW` | Location Updates Resumed |
| `LOW_BATTERY` | - | `MEDIUM` | Low Battery Warning |
| `CRITICAL_BATTERY` | - | `CRITICAL` | Critical Battery Level |
| `SOS` | - | `CRITICAL` | Emergency SOS Triggered |
| `SOS_CANCELLED` | - | `LOW` | SOS Cancelled |
| `MEDICATION_MISSED` | - | `MEDIUM` | Medication Missed |
| `VEHICLE_TRAVEL` | - | `MEDIUM` | Vehicle Travel Detected |
| `OVERSPEED` | - | `HIGH` | Excessive Speed Detected |

---

## 3. Status Lifecycle & Mutations

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: System Generated (Risk Engine / Scheduler)
    ACTIVE --> ACKNOWLEDGED: Caregiver Clicks "Acknowledge"
    ACTIVE --> RESOLVED: Caregiver Clicks "Resolve" or Patient Returns to Safe Area
    ACKNOWLEDGED --> RESOLVED: Caregiver Clicks "Resolve"
    RESOLVED --> [*]: Terminal State (Immutable)
```

- Mutations are restricted to forward transitions only via `PATCH /api/patients/{patient_id}/alerts/{alert_id}`.
- Re-opening a resolved alert is prohibited (`422 Unprocessable Entity`).

