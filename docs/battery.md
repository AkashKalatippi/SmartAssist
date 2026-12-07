# Battery Status & Device Telemetry

> [!NOTE]
> **Technical Monitoring Disclaimer**: Battery telemetry is collected solely for technical device reachability monitoring. It never represents medical status or vital signs.

---

## 1. Overview

SmartAssist continuously monitors patient device battery telemetry to anticipate lost connections, guide caregiver interventions, and prevent unmonitored wandering episodes due to discharged mobile phones or laptops.

Key mechanisms:
1. **Patient-Side Battery Query**:
   - Queries `navigator.getBattery()` (W3C Battery Status API).
   - Graceful fallback: If unavailable or access is restricted, the UI displays *"Battery info not available on this device"*, and `battery_level` / `is_charging` are transmitted as `null` (never invented).
   - Dynamic event listeners: Attaches handlers to `levelchange` and `chargingchange` events to capture updates in real time.
2. **Telemetry Ingestion**:
   - Transmits `battery_level` (fraction 0.0 - 1.0) and `is_charging` (boolean) with every GPS location report.
   - Dispatches a dedicated 60-second keepalive heartbeat while location sharing is active to report device battery even when the patient is stationary.
3. **Caregiver Visualizations**:
   - Patient roster cards show battery percentage with charging badge (`Zap` / `BatteryWarning` / `Battery`).
   - Map pin popups display battery level with color thresholds:
     - $\ge 50\%$: Emerald (`#10b981`)
     - $20\% - 49\%$: Amber (`#f59e0b`)
     - $< 20\%$: Rose (`#ef4444`)
     - `(⚡ Charging)` badge when actively connected to a power source.
   - Active patient header displays a high-visibility battery status pill.
   - Location details panel includes a mini 24-hour SVG sparkline trajectory with Min, Max, and Sparse Data indicators.
4. **Backend Alert Rules & Hysteresis**:
   - `BATTERY_LOW` (Medium severity): Triggered when battery drops below $20\%$ and device is not charging.
   - `BATTERY_CRITICAL` (Critical severity): Triggered when battery drops below $10\%$ and device is not charging (supersedes Low Battery).
   - Hysteresis Clearance: Auto-resolves active battery alerts when the device is plugged in (`is_charging = true`) or the battery level recovers to $\ge 25\%$, preventing alert flapping.
   - Stale-Battery Alert: If location updates stop, emits `LOCATION_UPDATES_STOPPED` with:
     *"Location updates stopped, last battery was N%"*.

