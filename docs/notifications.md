# Notifications (Final Completion Phase)

## What this is, and what it deliberately is not

`notification_logs` (already part of the Phase 3 schema) records one
append-only row per notification attempt for an alert. This
implementation logs and displays notifications on the caregiver
dashboard. **It does not send a real email or SMS.** No external
provider is integrated.

This is a deliberate, honest choice, not an oversight: the phase
requirement is explicit that "if no external provider is configured,
provide a safe development/test implementation... do NOT pretend an
SMS/email was actually delivered." Rather than build a fake-looking
EMAIL/SMS integration that silently does nothing, this implementation
uses only the `DASHBOARD` channel — and a dashboard notification is
genuinely delivered the moment it's created, because appearing in
`GET /api/patients/{id}/notifications` **is** the delivery for that
channel. Marking it `DELIVERED` is therefore accurate, not fabricated.

## How a notification is created

Every notification is created as a side effect of alert generation
(`app/services/risk_detection_service.py` → `alert_service.create_alert`
→ `notification_service.notify_caregivers_of_alert`) — there is no
endpoint to create one directly, and none is needed: a notification
without a triggering alert would have nothing meaningful to say.

For each new alert, one `NotificationLog` row is created per caregiver
currently assigned (active) to that patient — found via
`patient_caregivers` joined to `users`, the same authorization
relationship every other patient-scoped endpoint relies on. If (in a
rare race) no caregiver is currently assigned, zero rows are created —
not an error, just nothing to notify.

Each row: `channel = DASHBOARD`, `status = DELIVERED`, `sent_at` and
`delivered_at` both set to the creation time, `message` a short
human-readable string naming the alert type and reason (e.g.
`"ANOMALOUS_MOVEMENT: Recent movement was flagged as statistically
unusual compared with this patient's own history."`).

## API

`GET /api/patients/{patient_id}/notifications` — caregiver-protected
(`get_authorized_patient`), read-only, newest-first (`created_at DESC`),
same bounded `limit`/`offset` pagination convention as location history
and alerts (`items`, `limit`, `offset`, `returned_count`, `has_more`,
computed via the same "fetch `limit+1`" trick, no COUNT query).

## Future real-provider integration

`EMAIL_PROVIDER_API_KEY` and `SMS_PROVIDER_API_KEY` remain documented
placeholders in `backend/.env.example`, exactly as the original phase
plan anticipated. Adding a real channel later means: implement a
`send_via_email`/`send_via_sms` function that actually calls a
provider, set `status` based on that call's real outcome
(`SENT`/`FAILED` with `failure_reason`, `DELIVERED` only once a
provider confirms delivery, e.g. via webhook), and extend
`notify_caregivers_of_alert` to attempt every currently-configured
channel, not just `DASHBOARD`. None of that exists yet, and this
system never claims otherwise.

## Frontend

Notifications are shown as a read history — the caregiver dashboard's
"Notifications" section lists them via the same page's existing
patient-switching/stale-response protections. Since a new notification
only ever appears alongside a newly created alert, the notification
list is refreshed on the same polling tick as risk/alerts (see
docs/ml-risk-detection.md) — no separate polling loop.
