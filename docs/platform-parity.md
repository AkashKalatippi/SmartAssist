# Platform Parity Matrix: Web vs. Android (Capacitor)

This document tracks feature parity across the **Web** application and the **Android Native App** (Capacitor), verifying that all features function without regression across both environments from the single shared codebase.

---

## 1. Feature Parity Matrix

| Feature | Web Support | Android App Support | Status | Automated Test(s) | Manual Verification Steps |
| :--- | :---: | :---: | :---: | :--- | :--- |
| **Caregiver Authentication** | SessionStorage JWT | SecureStorage JWT + Biometric/Keychain | **Parity** | `tests/integration/test_mobile_endpoints.py`<br>`frontend/src/pages/LoginPage.test.jsx` | 1. Enter email/password on login screen.<br>2. Confirm token persists and redirects to `/dashboard`.<br>3. Verify token survives app backgrounding/resume. |
| **Patient Authentication** | SessionStorage JWT | SecureStorage JWT | **Parity** | `frontend/src/pages/PatientLoginPage.test.jsx` | 1. Enter one-time patient credentials.<br>2. Verify redirection to `/patient/home`. |
| **Dynamic Server Connection** | Proxy / Environment | Settings Modal + Dynamic Base URL | **Parity** | `frontend/src/platform/platform.test.js` | 1. Tap server settings cog on login/role chooser.<br>2. Enter LAN IP (e.g. `http://192.168.1.50:8000`) or emulator alias (`http://10.0.2.2:8000`).<br>3. Tap "Test Connection" and verify 200 OK. |
| **Patient Selector & List** | Dropdown / Grid | Dropdown + Mobile Bottom Nav sheet | **Parity** | `frontend/src/pages/DashboardPage.test.jsx` | 1. View authorized patients.<br>2. Select patient and verify map, history, and alerts switch without race conditions. |
| **Add Patient Modal** | Dialog + Portal | Dialog + Portal (Safe Area Aware) | **Parity** | `frontend/src/components/AddPatientModal.test.jsx` | 1. Tap "+ Add Patient".<br>2. Submit details.<br>3. Verify one-time credentials modal shows password and copy button. |
| **Location Picker (Search & Drag)** | Nominatim + Leaflet | Nominatim + Leaflet Touch Drag | **Parity** | `frontend/src/components/LocationPicker.test.jsx` | 1. Search city or address (debounced >=500ms).<br>2. Tap map to place pin.<br>3. Drag pin to fine-tune; verify reverse geocoding address updates on drag end.<br>4. Adjust radius slider (50m - 5000m). |
| **Safe Zone Management** | Create / Edit / Delete | Create / Edit / Delete | **Parity** | `frontend/src/pages/DashboardPage.test.jsx` | 1. Open safe zone panel.<br>2. Edit existing zone; verify pin loads at current center.<br>3. Save and verify live map reflects new radius. |
| **Archive & Delete Patient** | Danger Zone (Name prompt) | Danger Zone (Name prompt) | **Parity** | `frontend/src/pages/DashboardPage.test.jsx` | 1. Scroll to Danger Zone.<br>2. Archive patient -> verify filtered out.<br>3. Tap Delete -> type exact name -> confirm complete cascade. |
| **Live Map Visualization** | Leaflet OSM | Leaflet OSM (Pinch zoom / Touch) | **Parity** | `frontend/src/components/LiveMap.test.jsx` | 1. Inspect patient marker, accuracy circle, and pulse.<br>2. Verify geofence polygon/circle renders.<br>3. Pinch zoom and pan map. |
| **Location History & Breadcrumbs** | Chronological polyline | Chronological polyline | **Parity** | `frontend/src/pages/DashboardPage.test.jsx` | 1. Open History tab.<br>2. Filter by date/time.<br>3. Paginate through previous/next 50 observations. |
| **Risk Assessment (ML)** | Technical monitoring panel | Technical monitoring panel | **Parity** | `frontend/src/components/RiskPanel.test.jsx` | 1. View technical risk score (0-100%).<br>2. Verify disclaimer: "Technical monitoring only, not medical diagnosis".<br>3. If data < 5 observations, verify "INSUFFICIENT_DATA" progress bar. |
| **Alerts Management** | Acknowledge & Resolve | Acknowledge & Resolve | **Parity** | `frontend/src/components/AlertsAndNotifications.test.jsx` | 1. View active geofence/battery/SOS alerts.<br>2. Tap "Acknowledge" -> status changes to ACKNOWLEDGED.<br>3. Tap "Resolve" -> disappears from active list. |
| **Emergency Contacts & Dialing** | `tel:` link | Native Dialer (`openExternal`) | **Parity** | `frontend/src/platform/platform.test.js` | 1. Tap emergency contact phone number.<br>2. Web: triggers browser tel protocol.<br>3. Native: launches Android dialer with number pre-filled. |
| **Hospital Finder** | Manual OSM Overpass search | Manual OSM Overpass search | **Parity** | `frontend/src/pages/DashboardPage.test.jsx` | 1. Click "Find Nearby Hospitals" (never auto-triggers).<br>2. View hospital list with distance.<br>3. Tap "Directions" -> opens Google Maps intent or web OSM directions. |
| **Voice Messages (Caregiver)** | MediaRecorder / File Upload | MediaRecorder / File Upload | **Parity** | `frontend/src/components/VoiceMessagesPanel.test.jsx` | 1. Record voice note or choose audio file.<br>2. Send message.<br>3. Verify uploaded to patient queue. |
| **Voice Messages (Patient)** | Audio Playback + TTS | Audio Playback + TTS Fallback | **Parity** | `frontend/src/pages/PatientHomePage.jsx` | 1. Patient taps "Play Voice Message".<br>2. Audio plays with visual speaker animation.<br>3. If text-only, web/native SpeechSynthesis speaks comforting message. |
| **Medication Reminders** | Today's doses & audio alarm | Today's doses + Native Alarms | **Parity** | `frontend/src/pages/PatientHomePage.jsx` | 1. Patient views due doses.<br>2. Tap "Take" -> records taken_at timestamp with haptic feedback.<br>3. Tap "Snooze" -> snoozes for 15 minutes.<br>4. Android: exact native notification fires with TAKEN/SNOOZE action buttons. |
| **Patient Background Location** | WatchPosition + Heartbeat | Background Geolocation + Queue | **Parity** | `frontend/src/platform/platform.test.js` | 1. Patient logs in -> prominent disclosure shown.<br>2. Tap "Enable Safety Protection" -> grant permissions.<br>3. Turn off screen or switch apps -> observations continue sending.<br>4. Reconnect on airplane mode -> offline queue batches and syncs. |
| **SOS Emergency Button** | 3s hold / countdown | 3s hold + Haptic vibration | **Parity** | `frontend/src/components/SOSButton.test.jsx` | 1. Tap or hold SOS button.<br>2. 3-second visual countdown with ticking haptic pulse.<br>3. Triggers critical alert to all caregivers. |
| **Battery Telemetry** | Battery Status API | Device Plugin (`@capacitor/device`) | **Parity** | `frontend/src/pages/PatientHomePage.battery.test.jsx` | 1. Patient battery level and charging state sent with location telemetry.<br>2. Caregiver sees live battery indicator and low-battery warning. |
| **Hardware Back Button** | N/A (Browser back) | Native Back Handler | **Android Specific** | `frontend/src/platform/platform.test.js` | 1. Open modal -> tap Android back button -> modal closes.<br>2. On root screen -> tap back button twice within 2 seconds -> app exits cleanly. |

---

## 2. Leaflet Mobile Touch Audit Summary

- **Attribution & Tiles**: Uses standard HTTPS tile provider (`https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`). Works reliably in Android WebView with scheme `https://localhost`.
- **Touch Zoom & Gesture Panning**: `touchZoom: true` and `tap: false` configured on all Leaflet map instances (`LiveMap.jsx` and `LocationPicker.jsx`). Eliminates the 300ms click delay and touch event cancellation on modern WebViews.
- **Draggable Pins**: Map pin dragging in `LocationPicker` calibrated with 36x36dp touch target and visual pulse animation for responsive drag manipulation.
- **Safe Area Insets**: Map zoom controls and floating layer buttons are padded above mobile navigation sheets and bottom safe areas (`env(safe-area-inset-bottom)`).
