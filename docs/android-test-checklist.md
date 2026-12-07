# SmartAssist Android Manual Smoke-Test Checklist

This checklist verifies all features on a physical Android device or Android Emulator.

---

## Pre-Flight Setup
- [ ] Backend running: `.\run_backend.bat` (listening on `0.0.0.0:8000`).
- [ ] Device/emulator has network connectivity to backend machine (verify via ping or browser).
- [ ] APK installed: `adb install -r release/SmartAssist-debug.apk`.

---

## Test Cases

### 1. First Launch & Role Chooser
- [ ] Launch SmartAssist from device home screen.
- [ ] Verify splash screen smoothly transitions to **Role Chooser** screen.
- [ ] Verify clean, centered card with teal accent and two role options:
  - "I am a Patient"
  - "I am a Caregiver"
- [ ] Tap the **Server Settings** (gear icon) in the top-right header:
  - Enter backend server address (`http://10.0.2.2:8000` for emulator or `http://192.168.1.X:8000` for Wi-Fi LAN).
  - Tap **Test Connection** -> Verify green "Connected (200 OK)" indicator.
  - Tap **Save Settings** -> Verify banner confirms active endpoint.

### 2. Patient Experience
- [ ] On Role Chooser, tap "I am a Patient".
- [ ] Enter patient login credentials (created via caregiver portal).
- [ ] Verify **Location Permission Disclosure Modal** appears with clear explanation of background tracking and caregiver sharing.
- [ ] Tap "Enable Safety Protection" -> Grant Foreground and Background location permissions ("Allow all the time").
- [ ] Verify Patient Home page renders:
  - Big status badge ("Safe Area" with green checkmark or "Outside Safe Area" with warning).
  - Current battery level and charging indicator.
  - Today's medication cards with high-contrast "Take" and "Snooze" buttons.
  - Large red **SOS Button** (minimum 72dp touch target).
- [ ] **Emergency SOS Test**:
  - Press and hold the SOS button.
  - Verify tactile countdown (3... 2... 1...) with haptic vibration ticks.
  - Release before 3s -> Verify canceled cleanly.
  - Hold for full 3s -> Verify SOS confirmed alert state.
- [ ] **Medication Dose Action**:
  - Tap "Take" on a due dose -> Verify haptic success tick and dose status updates to "taken".
  - Tap "Snooze" -> Verify snoozed by 15 minutes.
- [ ] **Voice Message Playback**:
  - If a voice note from caregiver exists, tap "Listen".
  - Verify audio plays through device speaker.
  - If text note, verify speech synthesis speaks the message cleanly.

### 3. Caregiver Experience
- [ ] Return to Role Chooser or logout -> Choose "I am a Caregiver".
- [ ] Log in with caregiver credentials.
- [ ] Verify caregiver dashboard loads:
  - Mobile bottom navigation visible with tabs: **Patients**, **Map**, **Alerts**, **Messages**, **More**.
  - Patient switcher allows selecting patient.
- [ ] **Live Map & Gestures**:
  - Navigate to Map tab.
  - Verify patient marker renders at coordinates.
  - Test pinch-to-zoom and two-finger map panning.
  - Verify OpenStreetMap tiles load clearly without visual glitches.
- [ ] **Location Picker (Safe Zone)**:
  - Tap "Add Safe Zone" or edit stay area.
  - Verify Location Picker modal opens centered.
  - Type address in search bar -> Verify debounced search results appear.
  - Select address -> Map flies to location and drops pin.
  - Touch and drag pin -> Verify pin follows finger smoothly; on release, reverse-geocoded address updates.
  - Adjust radius slider -> Verify live circle scales proportionally.
  - Save zone -> Verify modal closes and new zone appears on map.
- [ ] **Alerts & Actions**:
  - Trigger geofence breach or SOS from patient phone.
  - Verify active alert banner appears on Caregiver Alerts tab.
  - Tap "Acknowledge" -> status changes.
  - Tap "Resolve" -> alert clears from active list.

### 4. Hardware Back Button Handling
- [ ] Open Server Settings modal -> Press device hardware Back button -> Modal closes without exiting app.
- [ ] Open Add Patient dialog -> Press Back button -> Dialog closes.
- [ ] On Dashboard root -> Press Back button once -> Toast "Press back again to exit" appears.
- [ ] Press Back button again within 2 seconds -> App exits cleanly to Android home screen.

### 5. Offline Queueing & Reconnect
- [ ] On Patient mode, enable Airplane mode (disconnecting network).
- [ ] Move or wait for GPS update -> Verify offline banner "Offline - observations queued locally" appears.
- [ ] Disable Airplane mode (reconnect network) -> Verify queue flushes and observations sync to backend Neon database.
