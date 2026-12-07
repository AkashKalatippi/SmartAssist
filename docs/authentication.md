# Authentication & Authorization

## Two different identities

- **Authenticated user (caregiver/authorized user):** has a row in
  `users`, registers, logs in, receives a JWT, and accesses protected
  APIs. Represented by `app/models/user.py`.
- **Patient:** the monitored person. Has no password, no JWT, and
  never authenticates through this system — `patients` has no
  authentication columns at all (see `docs/database-schema.md`). A
  patient's own tracking mechanism is a separate design, addressed in
  a later phase.

A caregiver's access to a specific patient is controlled entirely
through `patient_caregivers` (see "Authorization" below) — a valid
JWT identifies a caregiver, but never grants access to any patient by
itself.

## Registration and login

- `POST /api/auth/register` — creates a `users` row. Every
  self-registered account is created with `role=CAREGIVER`; the
  request body has no `role` field, so a caller can never grant
  itself `ADMIN`. Duplicate emails are rejected (checked before
  insert, and guarded again by the `users.email` unique constraint on
  commit, in case of a race between two concurrent registrations).
  Returns the created user via `UserResponse` — never the password or
  its hash.
- `POST /api/auth/login` — verifies the password, then (only after
  credentials are confirmed valid) checks `is_active`. Read-only: a
  login attempt never writes to the database. An unknown email and a
  correct-email-wrong-password both return the exact same
  `401 {"detail": "Invalid email or password."}` — this is
  deliberate, to avoid revealing whether an email is registered
  (account enumeration). An inactive account instead returns a
  distinct `403`, since at that point the password has already been
  confirmed correct and there is no enumeration risk left to guard
  against.
- Email is normalized identically in both places
  (`auth_service.normalize_email`: trim whitespace, lowercase) — a
  user who registers as `Person@Example.com` can log in as
  `person@example.com`.

## Password hashing

`app/services/security.py` wraps Argon2 (`argon2-cffi`), using the
library's own default parameters — there is no documented, tested
reason for this project to override them. Passwords are never logged
and never appear in any response.

## JWT

- Signed with `HS256` (symmetric — the same backend that issues
  tokens is the only one that ever verifies them, so there's no need
  for asymmetric signing).
- Payload carries only the minimum needed to authenticate a later
  request: `sub` (user id), `role`, `iat`, `exp`. Nothing else —
  never a password/hash, and never any patient data (medical notes,
  emergency contacts, location, safe zones). A JWT is signed, not
  encrypted, so anything in the payload is effectively public to
  whoever holds the token.
- Expiration is configurable via `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`
  (default 30 minutes) — deliberately short-lived rather than
  long-lived, since this system handles patient safety data.
- `JWT_SECRET_KEY` and `JWT_ALGORITHM` live only in `backend/.env`
  (git-ignored); `backend/.env.example` documents the expected keys
  with placeholders only.

## `get_current_user` — the database is authoritative

`app/api/deps.py::get_current_user` decodes and verifies the JWT,
then loads the user fresh from PostgreSQL and re-checks `is_active` on
every single request. The token's signature being valid is not enough
by itself: a token stays validly signed until it expires even if an
admin deactivates the account five minutes after issuing it, so
`is_active` is never trusted from the token — only ever from a live
database read.

Token failures (missing header, malformed token, bad signature,
expired token, or the token pointing at a user that is inactive or no
longer exists) all return the same `401 {"detail": "Not authenticated."}`,
deliberately not distinguishing between them in the response.

## Authorization: patient assignment

`app/services/authorization.py::user_can_access_patient(db, user_id, patient_id)`
is the single reusable check: it queries `patient_caregivers` for an
**active** assignment row linking that user to that patient. This is
independent of any specific resource — later patient/location/
geofence/alert/history endpoints (future phases) call this same
function rather than re-implementing the check.

`app/api/deps.py::require_patient_access` wraps it as a FastAPI
dependency for a route with a `patient_id` path parameter: it first
resolves `get_current_user`, then calls `user_can_access_patient`,
raising `403` if the assignment isn't there. No patient API exists
yet to attach this to (out of scope for this phase) — it's built now
so those future endpoints have it ready.

The intended chain for every future patient-scoped endpoint:

```
JWT → authenticated user → role/permission check → patient assignment check → patient resource
```

A valid JWT alone never means "can access every patient." `patient_id`
from a request is never trusted on its own — access is only ever
decided by looking up the current state of `patient_caregivers`.

## CORS

Not configured in this phase. No frontend is calling these APIs yet
(the React auth UI is out of scope here — see Phase 4's scope), so
adding CORS middleware now would be speculative configuration for a
consumer that doesn't exist yet. It will be added when frontend
integration actually begins.

## Testing

- `tests/unit/test_security.py` — password hashing and JWT
  creation/verification, no database required.
- `tests/integration/test_auth.py` — registration, login, and `/me`
  against the real FastAPI app and Neon, including the enumeration,
  inactive-account, and invalid-token cases. Every user created by
  these tests is deleted in a fixture teardown (the app's own
  request-scoped sessions commit within each request, so — unlike the
  direct-session tests elsewhere — a rollback after the fact isn't an
  option here).
- `tests/integration/test_authorization.py` — verifies
  `user_can_access_patient` directly: an assigned caregiver passes, an
  unassigned one doesn't, a revoked (`is_active=False`) assignment
  doesn't, and access to one patient never leaks into access to
  another. Rows are rolled back, never committed.
