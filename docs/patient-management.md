# Patient Management

No schema change in this phase — the Phase 3 `Patient` model already
covered everything needed (name, date of birth, gender, phone,
address, medical notes, photo reference, status, timestamps). No
Alembic migration was created.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/patients` | Create a patient; creator receives a caregiver assignment |
| GET | `/api/patients` | List patients the caller is assigned to |
| GET | `/api/patients/{patient_id}` | Retrieve one authorized patient |
| PATCH | `/api/patients/{patient_id}` | Partially update patient fields |
| PATCH | `/api/patients/{patient_id}/status` | Change status (ACTIVE/INACTIVE/ARCHIVED) |

`PATCH` (not `PUT`) was chosen for updates: callers send only the
fields they're changing, and `PatientUpdate` applies exactly the
fields present in the request (`model_dump(exclude_unset=True)`) —
this is safer than `PUT`'s full-replace semantics, which would risk a
client accidentally clearing fields it didn't mean to touch.

## Every patient endpoint requires authorization, not just authentication

`get_current_user` (Phase 4) only establishes *who* is calling. Every
patient-scoped route additionally goes through one of two dependencies
in `app/api/deps.py`:

- `get_authorized_patient` — loads the `Patient` row and confirms an
  active `patient_caregivers` assignment for the current user, used by
  `GET/PATCH /api/patients/{patient_id}` and the status endpoint.
- `require_patient_access` — the same check, for a future endpoint
  that only needs to keep using the caller's own identity rather than
  the patient row itself.

Both raise the exact same `404 {"detail": "Patient not found."}`
whether the patient doesn't exist at all or simply isn't assigned to
this caller — verified by
`test_unauthorized_and_nonexistent_patient_return_identical_response`.
This is a deliberate change from Phase 4's original `require_patient_access`
(which returned `403`): a `403` would confirm to an unauthorized caller
that a given `patient_id` is valid, which is exactly the kind of
enumeration this phase's spec calls out as unacceptable. `list_patients`
never needs this problem in the first place — it only ever returns
rows reachable through the caller's own `patient_caregivers` join, so
there's no `patient_id` path parameter to probe.

`current_user.role == "CAREGIVER"` is never treated as sufficient
authorization anywhere in this code — role identifies the *kind* of
authenticated user, never which patients they can reach. Every
patient-scoped operation goes through the assignment check above.

## Creation is one transaction

`patient_service.create_patient` inserts the `Patient` row, flushes to
obtain its generated id, then inserts the creator's `PatientCaregiver`
row, and only commits once both succeed. If the assignment insert
fails for any reason (verified with a forced foreign-key violation in
`test_failed_creator_assignment_rolls_back_patient_creation`), the
whole transaction rolls back — the patient row is never left behind
without the one assignment that would make it reachable.

## Listing defaults to ACTIVE, but nothing is hidden permanently

`GET /api/patients` filters by `status` (default `ACTIVE` when the
query parameter is omitted). Passing `?status=ARCHIVED` or
`?status=INACTIVE` returns exactly those patients — archiving a
patient only removes them from the *default* view, never from the
system, and they remain individually retrievable by id regardless of
status (`GET /api/patients/{id}` does not filter by status at all).
`limit`/`offset` query parameters (default 50 / 0, max 200) keep the
query bounded without building a full pagination envelope this phase
doesn't need yet.

## Status changes are soft, and historical tables are never touched

`PATCH /api/patients/{patient_id}/status` only ever updates the
`status` column. There is no delete endpoint. Archiving/deactivating a
patient has zero effect on `locations`, `alerts`, `ml_results`, or
`notification_logs` — those tables' `RESTRICT` foreign keys (Phase 3)
mean a patient row can't even be hard-deleted while any of that
history exists, reinforcing the same soft-lifecycle intent at the
database level.

## Caregiver assignment scope

Only the minimum required by this phase was built: the patient
creator automatically receives an assignment, and the reusable
`user_can_access_patient` check (Phase 4) enforces it everywhere.
A dedicated "assign another caregiver to a patient" endpoint was
deliberately not built — Phase 5's own instructions call this
optional when not yet necessary, and adding it now would be
speculative: nothing in this phase's authorization model changes
based on how many caregivers a patient has, only on whether an active
assignment row exists for the caller.

## Response safety

`PatientResponse` lists its fields explicitly rather than serializing
the ORM object as-is, so the model's relationship collections
(`locations`, `alerts`, `ml_results`, `caregiver_links`, ...) never
leak into a patient response — those get their own dedicated,
scoped endpoints in later phases.
