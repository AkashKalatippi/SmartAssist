# Device Status Alerts — Low Battery & Location Updates Stopped

> **This is TECHNICAL MONITORING only.** Battery level and location
> freshness are device signals. No inference is made about a patient's
> medical or physical condition from these signals.

## Battery Alerts

| Alert Type | Severity | Threshold | Auto-resolve |
|------------|----------|-----------|--------------|
| `LOW_BATTERY` | MEDIUM | ≤ 20 % | Yes — when ≥ 25 % or charging |
| `CRITICAL_BATTERY` | HIGH | ≤ 10 % | Yes — when ≥ 25 % or charging |

### How it works

1. The patient app reads `navigator.getBattery()` on each location post.
2. `battery_level` (0.0–1.0 fraction), `is_charging` (bool) are sent with every location.
3. If the Battery Status API is **unavailable** (iOS Safari, Firefox), `battery_level` is `null`.
   We **never guess or fabricate** a value.
4. The backend `battery_service.evaluate_battery_alerts()` runs on every ingest.
5. A 25 % **hysteresis clear threshold** (above the 20 % low threshold) prevents alert
   flapping when the battery hovers at the boundary.
6. `CRITICAL_BATTERY` supersedes `LOW_BATTERY` — the low alert is auto-resolved first.

### Configuration (`.env`)

```
BATTERY_LOW_PERCENT=20        # Fraction × 100; must be > BATTERY_CRITICAL_PERCENT
BATTERY_CRITICAL_PERCENT=10   # Fraction × 100
```

## Location Updates Stopped

| Alert Type | Severity | Trigger | Auto-resolve |
|------------|----------|---------|--------------|
| `LOCATION_UPDATES_STOPPED` | MEDIUM | No update for N minutes | Yes — on next update |

### Honest wording

The alert reason reads:  
*"No location updates since 14:32 UTC (14 min ago). The app may be closed or the device out of reach."*

We **never** say "phone is off" — we have no such signal. The patient's last-known
coordinates are shown; the UI labels them **"Last known location (N min ago)"**.

### Configuration

```
LOCATION_UPDATES_STOPPED_AFTER_MINUTES=5    # Per-deployment default; caregiver can override
```

### 60-second heartbeat

The patient app sends a `POST /api/patient-portal/location` with `is_heartbeat=true`
every 60 seconds while sharing is active but the device has not moved
(`watchPosition` does not fire when stationary). This lets the scheduler
distinguish **stationary** (heartbeats arriving) from **stopped** (no heartbeats).

## Limitations

- **Battery Status API**: Not available on iOS (any browser) or Firefox on desktop.
  Affected patients will always show `battery_level: null`. The app displays
  *"Battery info not available on this device."* — not a fake value.
- **watchPosition accuracy**: Background GPS on some Android devices fires
  infrequently when the screen is locked. The 60-second heartbeat mitigates this.

