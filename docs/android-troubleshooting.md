# Android Troubleshooting & Common Pitfalls

This guide addresses common setup, networking, build, and runtime issues encountered when running SmartAssist on Android.

---

## 1. Network & Server Connectivity

### Symptom: `ERR_CONNECTION_REFUSED` / "Could not reach server"
- **Cause 1**: The app is trying to connect to `http://localhost:8000` or `http://127.0.0.1:8000`. On Android, `localhost` refers to the mobile device itself, not your host computer.
  - **Fix for Android Emulator**: Open **Server Settings** in the app and set Server URL to:
    ```
    http://10.0.2.2:8000
    ```
  - **Fix for Physical Device**: Find your machine's Wi-Fi LAN IP (e.g. `192.168.1.150` via `ipconfig`) and set Server URL to:
    ```
    http://192.168.1.150:8000
    ```
- **Cause 2**: Backend is bound only to loopback (`127.0.0.1`) instead of all network interfaces (`0.0.0.0`).
  - **Fix**: Run the backend using `.\run_backend.bat` or `uvicorn backend.app.main:app --host 0.0.0.0 --port 8000`.
- **Cause 3**: Windows Firewall is blocking inbound connections on port 8000.
  - **Fix**: Allow port 8000 in Windows Firewall:
    ```powershell
    New-NetFirewallRule -DisplayName "SmartAssist Backend 8000" -Direction Inbound -LocalPort 8000 -Protocol TCP -Action Allow
    ```

### Symptom: `CORS Error` or `Preflight Request Failed`
- **Cause**: The Android WebView makes requests from origin `https://localhost` (or `capacitor://localhost`). If these origins are not listed in `CORS_ALLOWED_ORIGINS`, FastAPI will reject requests.
- **Fix**: Verify `backend/app/core/config.py` includes `https://localhost`, `capacitor://localhost`, and `http://localhost`.

### Symptom: `Cleartext HTTP traffic not permitted`
- **Cause**: Android 9+ blocks unencrypted HTTP traffic by default.
- **Fix**: `frontend/android/app/src/main/res/xml/network_security_config.xml` is configured to allow cleartext HTTP for `10.0.2.2`, `127.0.0.1`, and private development LAN IPs (`192.168.*`, `10.*`). For production, deploy backend with HTTPS.

---

## 2. Background Location & Battery Optimization

### Symptom: Tracking stops after the screen is turned off for several minutes
- **Cause**: Android's Doze Mode or aggressive OEM battery managers (e.g. Samsung OneUI, Xiaomi MIUI, Huawei EMUI) suspend background apps.
- **Fix**:
  1. In Android System Settings -> **Apps -> SmartAssist -> Battery**, select **"Unrestricted"** (or disable "Battery Optimization").
  2. In **Apps -> SmartAssist -> Permissions -> Location**, select **"Allow all the time"** (not "Allow only while using the app").
  3. Ensure the persistent foreground notification ("SmartAssist Safety Monitoring") is not dismissed or blocked in notification settings.

---

## 3. Local Alarms & Notifications

### Symptom: Medication alarm notification does not trigger at the exact scheduled time
- **Cause**: Android 12+ requires explicit user permission for exact alarms.
- **Fix**:
  1. On Android 12/13/14, go to **Settings -> Apps -> Special app access -> Alarms & Reminders -> SmartAssist** and toggle to **Allowed**.
  2. Verify device is not in "Do Not Disturb" mode, or add SmartAssist to the Priority/Alarms exception list.

---

## 4. Map & Tile Display

### Symptom: Map tiles appear grey or do not load
- **Cause 1**: Device has no internet connection.
- **Cause 2**: OpenStreetMap standard tile server rate-limiting. For high-volume production, configure a dedicated commercial tile provider (such as MapTiler or CARTO) via `VITE_MAP_TILE_URL` in `frontend/.env`.
- **Fix**: In `LocationPicker` and `LiveMap`, Leaflet is configured to display a graceful offline/error fallback if tile requests time out.
