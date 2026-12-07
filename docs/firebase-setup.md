# Firebase Cloud Messaging (FCM) Setup Guide

This guide describes how to configure optional native Firebase push notifications for SmartAssist.

---

## 1. Overview & Architecture

SmartAssist supports real-time push notifications across web and mobile:
- **Web**: Uses Web Push (VAPID) with Service Workers.
- **Android**: Uses **Firebase Cloud Messaging (FCM) HTTP v1 API** through `@capacitor/push-notifications` and backend service account tokens.
- **Graceful Fallback**: If Firebase is not configured, the app and backend operate cleanly in polling and local-notification mode without throwing unhandled exceptions or crashing.

---

## 2. Firebase Console Configuration

1. Visit [Firebase Console](https://console.firebase.google.com/) and create a project (e.g. `smartassist-production`).
2. Add an **Android App**:
   - **Package Name**: `com.smartassist.lostperson` (must match `appId` in `frontend/capacitor.config.json`).
   - **App Nickname**: `SmartAssist`.
3. Download the generated `google-services.json`.
4. Place the file at:
   `frontend/android/app/google-services.json`
5. Note: NEVER commit production Firebase credentials or service account files with private keys to public version control.

---

## 3. Enable Google Services Plugin in Gradle

If FCM push notifications are desired:
1. In `frontend/android/build.gradle`:
   ```groovy
   dependencies {
       classpath 'com.google.gms:google-services:4.4.2'
   }
   ```
2. In `frontend/android/app/build.gradle`:
   ```groovy
   apply plugin: 'com.google.gms.google-services'
   ```

---

## 4. Backend FCM HTTP v1 Service Account Setup

1. In Firebase Console, go to **Project Settings -> Service Accounts**.
2. Click **Generate New Private Key** to download the JSON service account key.
3. Place this JSON file in a secure location on the server (e.g. `/etc/smartassist/fcm-credentials.json` or local ignored directory `backend/fcm_credentials.json`).
4. Update `backend/.env`:
   ```bash
   FCM_CREDENTIALS_FILE=/path/to/fcm-credentials.json
   # Or set the JSON directly as an environment variable:
   # FCM_CREDENTIALS_JSON={"type": "service_account", ...}
   ```
5. When `backend/app/services/fcm_service.py` detects these credentials, it automatically exchanges them for short-lived Google OAuth2 tokens and delivers high-priority alerts to registered caregiver Android devices.

---

## 5. Token Lifecycle & Registration

- When a caregiver logs in on the Android app, `platform.notifications.pushRegister()` requests the registration token from FCM.
- The token is sent to the backend endpoint:
  ```http
  POST /api/devices/register
  Content-Type: application/json
  Authorization: Bearer <caregiver_jwt>

  {
    "device_token": "fcm_token_string",
    "platform": "android"
  }
  ```
- When emergency geofence breaches, low battery events, or SOS signals trigger, `notification_service.py` fans out the alert to all registered caregiver devices associated with that patient.
- Upon logout, `DELETE /api/devices/{token}` unregisters the token to prevent orphaned alerts.
