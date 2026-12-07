# Android Permissions and Privacy Policy

This document outlines the permission model, data handling policies, and patient privacy protections implemented in the SmartAssist Android application (`com.smartassist.lostperson`).

---

## 1. Declared Android Permissions & Justifications

Every permission in `frontend/android/app/src/main/AndroidManifest.xml` is tied to an explicit patient-safety capability:

| Permission | Protection Level | Purpose & Feature Justification |
| :--- | :--- | :--- |
| `android.permission.INTERNET` | Normal | Secure API communication with the SmartAssist backend service and OpenStreetMap tile servers over HTTPS. |
| `android.permission.ACCESS_NETWORK_STATE` | Normal | Detects online/offline connectivity status to buffer location observations locally and display offline status banners. |
| `android.permission.ACCESS_FINE_LOCATION` | Dangerous | High-accuracy GPS tracking to locate patients with Alzheimer's disease and determine geofence safety boundary breaches. |
| `android.permission.ACCESS_COARSE_LOCATION` | Dangerous | Wi-Fi and cell tower location fallback when GPS signals are obscured indoors. |
| `android.permission.ACCESS_BACKGROUND_LOCATION` | Dangerous | Continuous safety telemetry when the application is backgrounded or the patient's device screen is turned off. Requested only after prominent user disclosure. |
| `android.permission.FOREGROUND_SERVICE` | Normal | Required on Android 9+ to maintain continuous background safety tracking. |
| `android.permission.FOREGROUND_SERVICE_LOCATION` | Normal | Required on Android 14+ for foreground services accessing location telemetry. Accompanied by a persistent system notification indicating active protection. |
| `android.permission.POST_NOTIFICATIONS` | Dangerous | Delivers real-time emergency SOS alerts to caregivers and time-critical medication reminder alarms to patients. |
| `android.permission.SCHEDULE_EXACT_ALARM` | Normal / Special | Enables precise local medication dose alarms that trigger even when the phone is in Android Doze mode. |
| `android.permission.USE_EXACT_ALARM` | Normal | Standalone exact alarm permission for reliable medical adherence reminders. |
| `android.permission.VIBRATE` | Normal | Tactile haptic feedback for elderly patients when triggering SOS, feeling countdown ticks, or acknowledging medication doses. |
| `android.permission.RECORD_AUDIO` | Dangerous | Caregiver and patient two-way voice messaging for comforting reminders and updates. |
| `android.permission.WAKE_LOCK` | Normal | Wakes the device display when an emergency SOS or scheduled medication alarm activates. |
| `android.permission.RECEIVE_BOOT_COMPLETED` | Normal | Reschedules active medication reminder alarms and restarts safety telemetry after a device restart. |

---

## 2. Prominent In-App Disclosure & User Consent

Per Google Play Store Policy and privacy best practices:
1. **No Background Tracking Prior to Disclosure**: Background location is never requested silently.
2. **Dedicated Disclosure Screen**: Before invoking the Android system runtime permission dialogue, `LocationPermissionModal` presents:
   - Clear statement that location is shared exclusively with designated caregivers.
   - Purpose of tracking: wander prevention and geofence boundary alerts.
   - Explanation of the "Allow all the time" system option.
   - Instructions on how to revoke permissions at any time via App Settings.

---

## 3. Data Protection & Security Architecture

1. **Authentication Tokens**:
   - Stored in Android Keystore-backed secure hardware storage via `@aparajita/capacitor-secure-storage`.
   - Never stored in insecure plain-text `SharedPreferences` or browser `localStorage`.
2. **Access Control**:
   - Caregivers can only access patients for whom an explicit, active link exists in the `patient_caregivers` table.
   - Patients can only access their own profile and medication schedules (`PATIENT` role).
   - Patient ID provided by the client is never trusted implicitly.
3. **Local Backup Disabled**:
   - `android:allowBackup="false"` is set in `AndroidManifest.xml` to prevent token or state extraction via ADB backup.
4. **Disclaimers**:
   - Risk assessment algorithms provide technical safety monitoring, not clinical diagnosis.
   - Medication reminders assist adherence, not medical treatment advice.
