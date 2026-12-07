"""
End-to-end tests for the authentication API: registration, login, and
the protected /me endpoint, against the real FastAPI app and a real
Neon database.

Each test creates a uniquely-emailed user through the real HTTP API.
Unlike the direct-session tests in test_schema.py, the app's own
request-scoped sessions commit within each request, so a rollback
after the fact isn't possible here — cleanup is an explicit DELETE in
a fixture teardown instead.
"""

import uuid

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine
from app.main import app

REQUIRES_DB_MESSAGE = (
    "DATABASE_URL is not set in backend/.env. These tests require a "
    "real, migrated Neon database; they do not fake success."
)

TEST_PASSWORD = "correct-horse-battery"


def _unique_email() -> str:
    return f"auth-test-{uuid.uuid4()}@example.com"


async def _delete_user_by_email(email: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})


async def _set_user_active(email: str, is_active: bool) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE users SET is_active = :active WHERE email = :email"),
            {"active": is_active, "email": email},
        )


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def registered_user(client):
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE
    email = _unique_email()
    resp = await client.post(
        "/api/auth/register",
        json={"name": "Auth Test User", "email": email, "password": TEST_PASSWORD},
    )
    assert resp.status_code == 201
    try:
        yield {"email": email, "id": resp.json()["id"]}
    finally:
        await _delete_user_by_email(email)


# --- Registration ---


async def test_registration_response_excludes_password_fields(client):
    email = _unique_email()
    try:
        resp = await client.post(
            "/api/auth/register",
            json={"name": "Field Check", "email": email, "password": TEST_PASSWORD},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert "password" not in body
        assert "password_hash" not in body
    finally:
        await _delete_user_by_email(email)


async def test_password_is_stored_as_a_hash_not_plaintext(registered_user):
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT password_hash FROM users WHERE email = :email"),
            {"email": registered_user["email"]},
        )
        stored_hash = result.scalar_one()
    assert stored_hash != TEST_PASSWORD
    assert stored_hash.startswith("$argon2")


async def test_duplicate_registration_is_rejected(client, registered_user):
    resp = await client.post(
        "/api/auth/register",
        json={"name": "Duplicate", "email": registered_user["email"], "password": TEST_PASSWORD},
    )
    assert resp.status_code == 409


# --- Login ---


async def test_login_with_correct_credentials_succeeds(client, registered_user):
    resp = await client.post(
        "/api/auth/login",
        json={"email": registered_user["email"], "password": TEST_PASSWORD},
    )
    assert resp.status_code == 200
    assert "access_token" in resp.json()
    assert "password" not in resp.text


async def test_login_with_wrong_password_fails(client, registered_user):
    resp = await client.post(
        "/api/auth/login",
        json={"email": registered_user["email"], "password": "wrong-password"},
    )
    assert resp.status_code == 401


async def test_login_wrong_password_and_unknown_email_give_identical_responses(client, registered_user):
    """Guards against account enumeration via distinguishable error responses."""
    wrong_password_resp = await client.post(
        "/api/auth/login",
        json={"email": registered_user["email"], "password": "wrong-password"},
    )
    unknown_email_resp = await client.post(
        "/api/auth/login",
        json={"email": _unique_email(), "password": "wrong-password"},
    )
    assert wrong_password_resp.status_code == unknown_email_resp.status_code == 401
    assert wrong_password_resp.json() == unknown_email_resp.json()


async def test_login_with_inactive_account_is_rejected(client, registered_user):
    await _set_user_active(registered_user["email"], False)
    resp = await client.post(
        "/api/auth/login",
        json={"email": registered_user["email"], "password": TEST_PASSWORD},
    )
    assert resp.status_code == 403


# --- Protected /me endpoint ---


async def test_me_with_valid_token_succeeds(client, registered_user):
    login_resp = await client.post(
        "/api/auth/login",
        json={"email": registered_user["email"], "password": TEST_PASSWORD},
    )
    token = login_resp.json()["access_token"]

    me_resp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == registered_user["email"]
    assert "password" not in me_resp.text


async def test_me_without_token_is_rejected(client):
    resp = await client.get("/api/auth/me")
    assert resp.status_code == 401


async def test_me_with_malformed_token_is_rejected(client):
    resp = await client.get(
        "/api/auth/me", headers={"Authorization": "Bearer not-a-real-token"}
    )
    assert resp.status_code == 401


async def test_me_with_valid_signature_but_unknown_user_is_rejected(client):
    from app.services.security import create_access_token

    fake_token = create_access_token(user_id=uuid.uuid4(), role="CAREGIVER")
    resp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {fake_token}"})
    assert resp.status_code == 401
