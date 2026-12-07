# Restore Inventory (`8d36e72` -> `backup-after-redesign`)

This inventory classifies every file changed between pre-redesign commit `8d36e72` and `backup-after-redesign` (`91c2bd0`).
Branch `restore-old-ui` starts from `8d36e72` so the pre-redesign UI, layout, colours, fonts, tabs, wording, and alignment remain intact.

---

## (a) UI / Design / Redesign Files — **NOT Carried Over (Reverted / Excluded)**
These files introduced the Ionic redesign, new fonts, mobile bottom-tab shell, medicine wizard, or unified login that replaced the previous role chooser/login flow:

| File | Decision | Reason |
| :--- | :--- | :--- |
| `frontend/src/app-mobile/AdminMobileApp.jsx` | **Skipped** | Ionic mobile redesign shell not wanted; Admin uses existing UI theme. |
| `frontend/src/app-mobile/CaregiverMobileApp.jsx` | **Skipped** | Ionic mobile redesign shell not wanted. |
| `frontend/src/app-mobile/MedicineWizardModal.jsx` | **Skipped** | 7-step Ionic medicine wizard not wanted; keep existing medicine UI. |
| `frontend/src/app-mobile/MobileApp.test.jsx` | **Skipped** | Tests for excluded `app-mobile/` shell. |
| `frontend/src/app-mobile/MobileAppShell.jsx` | **Skipped** | Ionic router/shell wrapper not wanted. |
| `frontend/src/app-mobile/MobileEmptyState.jsx` | **Skipped** | Ionic mobile component not wanted. |
| `frontend/src/app-mobile/PatientMobileApp.jsx` | **Skipped** | Ionic mobile redesign shell not wanted. |
| `frontend/src/app-mobile/theme.css` | **Skipped** | Ionic theme / bundled Plus Jakarta Sans & Atkinson Hyperlegible fonts excluded. |
| `frontend/src/pages/UnifiedLoginPage.jsx` | **Skipped** | Replaced RoleChooser + dual login screens; keep original `RoleChooserPage`, `LoginPage`, `PatientLoginPage`. |
| `docs/design-system.md` | **Skipped** | Documents excluded Ionic/font redesign. |
| `@ionic/react`, `ionicons`, `@fontsource/*` in `frontend/package.json` | **Skipped** | Redesign UI dependencies excluded; only `capacitor-voice-recorder` and `capacitor-native-settings` are added. |

---

## (b) Backend / API / Migrations / Scripts / Deployment / Tests / Docs — **Carried Over (Non-Visual)**
| File | Decision | Notes |
| :--- | :--- | :--- |
| `backend/alembic/env.py` | **Carry Over** | `DIRECT_DATABASE_URL` support for migrations. |
| `backend/alembic/versions/q1f2g3h4i5j6_n1_read_state_and_geofence_fsm.py` | **Carry Over** | Keeps DB chain aligned with Neon (`voice_messages.read_at`, `patients.geofence_*`). |
| `backend/alembic/versions/r2g3h4i5j6k7_n4_admin_and_audit_logs.py` | **Carry Over** | Keeps DB chain aligned with Neon (`audit_logs`, `platform_settings`, `admin_sessions`). |
| `backend/app/api/admin.py`, `auth.py`, `deps.py`, `health.py`, `patient_portal.py`, `voice_messages.py` | **Carry Over** | Admin API, unified/admin auth & password change, `/health/ready`, read-state & geofence snooze endpoints. |
| `backend/app/core/config.py`, `backend/app/main.py` | **Carry Over** | Production CORS, proxy/security headers, request size limits, scheduler advisory lock. |
| `backend/app/models/__init__.py`, `audit_log.py`, `patient.py`, `user.py`, `voice_message.py` | **Carry Over** | Schema models matching `q1f2g3h4i5j6` and `r2g3h4i5j6k7`. |
| `backend/app/schemas/auth.py`, `voice_message.py` | **Carry Over** | Admin auth schemas & `read_at` field. |
| `backend/app/scripts/create_superuser.py`, `run_migrations.py` | **Carry Over** | Superuser CLI & advisory-locked migration runner. |
| `backend/app/services/auth_service.py`, `geofence_service.py`, `scheduler_service.py`, `security.py`, `voice_message_service.py` | **Carry Over** | Geofence FSM, `UserNotification.read_at` fix, `db.rollback()` scheduler fix, admin JWT/TOTP/lockout. |
| `backend/Dockerfile`, `backend/.dockerignore`, `backend/start.sh`, `render.yaml`, `railway.json`, `Procfile`, `fly.toml`, `scripts/set-api-url.ps1`, `scripts/set-api-url.sh`, `scripts/generate-release-keystore.ps1` | **Carry Over** | Cloud deployment & APK build/signing scripts. |
| `tests/unit/test_models.py`, `tests/integration/test_n1_fixes.py`, `tests/integration/test_n4_admin_and_unified_auth.py` | **Carry Over** | Regression tests for N1/R3-R4 and Admin/R5 (excluding any UI-redesign assumptions). |
| `docs/admin-guide.md`, `docs/android-build.md`, `docs/assumptions.md`, `docs/deployment.md`, `docs/known-issues-fixed.md`, `docs/offline-behaviour.md`, `docs/platform-parity.md`, `docs/security-audit.md` | **Carry Over / Update** | Updated to match restored old UI + R3-R9 fixes. |

---

## (c) Minimal UI Changes & Android Native / Config (Strictly Scoped to R3–R6)
| File | Decision | Scope |
| :--- | :--- | :--- |
| `frontend/src/platform/native.js`, `frontend/src/platform/web.js` | **Minimal Fix (R3)** | Native `capacitor-voice-recorder` + `capacitor-native-settings` (`granted`/`prompt`/`denied`/`permanently_denied`/hardware error), AAC/M4A. |
| `frontend/src/components/VoiceMessagesPanel.jsx`, `VoiceChatThread.jsx`, `NotificationCenter.jsx` | **Minimal Fix (R3–R4)** | True mic permission states + Open Settings button in existing style; server-driven read ticks & notification sync. |
| `frontend/src/pages/PatientHomePage.jsx` | **Minimal Fix (R3–R4)** | Native mic state handling; transition-based geofence alert/vibration once + silent banner + "I know, going home" snooze. |
| `frontend/src/pages/RoleChooserPage.jsx`, `LoginPage.jsx`, `PatientLoginPage.jsx`, `DashboardPage.jsx`, `ServerStatusBadge.jsx` | **Minimal Fix (R5–R6)** | Remove `ServerSettingsModal` / runtime URL UI in release; add small top-corner `Admin` button on RoleChooser/Login pages. |
| `frontend/src/components/ServerSettingsModal.jsx` | **Removed in Release (R6)** | Deleted runtime server URL modal per R6. |
| `frontend/src/pages/AdminLoginPage.jsx`, `AdminDashboardPage.jsx`, `App.jsx` | **Add (R5)** | Admin login styled identically to `LoginPage`, `/admin` panel using existing Tailwind theme; keep `/`, `/login`, `/patient/login`, `/dashboard`, `/patient/home` unchanged. |
| `frontend/src/lib/api.js`, `authToken.js`, `offlineOutbox.js`, `SOSButton.jsx` | **Carry Over (R6)** | Build-time `VITE_API_BASE_URL`, cold-start backoff, captive-portal detection, offline outbox & SMS/call SOS fallback. |
| `frontend/android/**` | **Carry Over Hardening (R6, R9)** | Keep old launcher icon/splash/app name; carry over `usesCleartextTraffic=false`, `allowBackup=false`, debug-only cleartext config, `BackgroundTrackingService.java`, R8 rules, `signingConfigs.release`. |
