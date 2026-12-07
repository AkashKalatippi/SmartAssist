# Android Build Guide for SmartAssist (Capacitor)

This guide documents how to build, run, debug, and package the SmartAssist Android application from the shared repository on Windows 10/11 or macOS/Linux.

---

## 1. Prerequisites & System Setup

### A. Core Tooling
- **Node.js**: v18.0.0 or higher (v24+ tested)
- **npm**: v9.0.0 or higher
- **Git**: v2.30 or higher

### B. Java Development Kit (JDK)
Android Gradle Plugin 8.7+ and Gradle 8.14 require an LTS Java runtime (**JDK 17 or JDK 21**).
> **Important JDK Version Note**: Gradle's Groovy parser does not support Java 25+ bytecode (error: `Unsupported class file major version 69`). If your machine only has Java 25 or 26 installed, install OpenJDK 17 or 21 LTS using winget or Eclipse Temurin:
```powershell
winget install EclipseAdoptium.Temurin.17.JDK
# Then set JAVA_HOME:
$env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-17-hotspot"
```

### C. Android SDK & Studio
- Install **Android Studio** (Koala, Ladybug, or newer).
- In Android Studio -> **Settings / Preferences -> Languages & Frameworks -> Android SDK**:
  - **SDK Platforms**: Android 14.0 (API 34) and/or Android 15.0 (API 35).
  - **SDK Tools**:
    - Android SDK Build-Tools 34.0.0+
    - Android SDK Command-line Tools (latest)
    - Android Emulator
    - Android SDK Platform-Tools
- **Set environment variables** (add to System Environment Variables):
  ```powershell
  $env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
  $env:Path += ";$env:ANDROID_HOME\platform-tools;$env:ANDROID_HOME\cmdline-tools\latest\bin"
  ```

---

## 2. Sync Web Assets to Android

Whenever changes are made in the React frontend:

```powershell
# From root directory
npm --prefix frontend run build:android
```

This runs:
1. `vite build` (generates compiled web assets in `frontend/dist`)
2. `npx cap sync android` (copies assets to `frontend/android/app/src/main/assets/public` and updates native plugin linkages).

---

## 3. Network Architecture & Server Settings

Because Android devices and emulators run on isolated networks, requests to `http://localhost:8000` will fail if not redirected:

### A. Android Emulator
The Android emulator maps your development machine's `localhost` to IP address **`10.0.2.2`**.
- In SmartAssist, open **Server Settings** (gear icon on Role Chooser or Login page).
- Set Server URL to: `http://10.0.2.2:8000`
- Tap **Test Connection** -> Verify `Connected (200 OK)`.

### B. Physical Android Device (Wi-Fi)
1. Ensure the development machine and phone are connected to the same Wi-Fi network.
2. Start the backend with binding to all network interfaces:
   ```cmd
   .\run_backend.bat
   ```
   *(Binds to `0.0.0.0:8000` and displays your machine's LAN IP, e.g. `192.168.1.100`)*.
3. On the phone in SmartAssist Server Settings, set:
   `http://192.168.1.100:8000`
4. Tap **Test Connection**.

---

## 4. Building the Debug APK via CLI

To build the debug APK directly via command line without opening Android Studio:

```powershell
# 1. Ensure JAVA_HOME and ANDROID_HOME are set
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"

# 2. Change to the android directory
cd frontend/android

# 3. Assemble Debug APK
.\gradlew.bat assembleDebug
```

The generated APK is located at:
`frontend/android/app/build/outputs/apk/debug/app-debug.apk`

Copy to the release directory for convenience:
```powershell
Copy-Item frontend/android/app/build/outputs/apk/debug/app-debug.apk release/SmartAssist-debug.apk
```

---

## 5. Running on Emulator or Physical Device

### A. Check Attached Devices
```powershell
adb devices
```
If an emulator or device is detected:
```
List of devices attached
emulator-5554   device
```

### B. Install & Run APK
```powershell
adb install -r release/SmartAssist-debug.apk
adb shell am start -n com.smartassist.lostperson/com.smartassist.lostperson.MainActivity
```

### C. Open Project in Android Studio
```powershell
npm --prefix frontend run android:open
```
Click **Run 'app'** (Green Play button) in Android Studio to automatically deploy, launch, and attach the native logcat debugger.

---

## 6. Release Build & Signing

To create an optimized, signed APK for distribution or internal testing:

1. **Generate a Keystore (one-time setup)**:
   ```cmd
   keytool -genkey -v -keystore smartassist-release.jks -keyalg RSA -keysize 2048 -validity 10000 -alias smartassist
   ```
   *(Store `smartassist-release.jks` securely; NEVER commit keystores or passwords to git).*

2. **Assemble Release APK**:
   ```powershell
   cd frontend/android
   .\gradlew.bat assembleRelease
   ```
   Output: `app/build/outputs/apk/release/app-release-unsigned.apk`

3. **Align & Sign APK**:
   ```cmd
   zipalign -v -p 4 app-release-unsigned.apk app-release-aligned.apk
   apksigner sign --ks smartassist-release.jks --out SmartAssist-release.apk app-release-aligned.apk
   ```
