"""
Fast, no-database checks for password hashing and JWT
creation/verification (app/services/security.py).
"""

import time
import uuid

import jwt
import pytest

from app.core.config import settings
from app.services.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

REQUIRES_JWT_MESSAGE = (
    "JWT_SECRET_KEY is not set in backend/.env. These tests require a "
    "real secret configured; they do not fake success."
)


def test_hash_password_does_not_return_plaintext():
    password = "correct-horse-battery-staple"
    hashed = hash_password(password)
    assert hashed != password
    assert password not in hashed


def test_verify_password_accepts_correct_password():
    password = "correct-horse-battery-staple"
    hashed = hash_password(password)
    assert verify_password(password, hashed) is True


def test_verify_password_rejects_wrong_password():
    hashed = hash_password("correct-horse-battery-staple")
    assert verify_password("wrong-password", hashed) is False


def test_verify_password_rejects_malformed_hash_without_raising():
    assert verify_password("anything", "not-a-real-hash") is False


def test_create_and_decode_access_token_round_trip():
    assert settings.is_jwt_configured, REQUIRES_JWT_MESSAGE
    user_id = uuid.uuid4()

    token = create_access_token(user_id=user_id, role="CAREGIVER")
    payload = decode_access_token(token)

    assert payload["sub"] == str(user_id)
    assert payload["role"] == "CAREGIVER"
    assert "exp" in payload
    assert "iat" in payload


def test_access_token_does_not_contain_extra_claims():
    """The JWT must carry only the minimum identity fields — nothing
    resembling patient data, contact info, or credentials."""
    token = create_access_token(user_id=uuid.uuid4(), role="CAREGIVER")
    payload = decode_access_token(token)
    assert set(payload.keys()) == {"sub", "role", "iat", "exp"}


def test_decode_access_token_rejects_expired_token():
    assert settings.is_jwt_configured, REQUIRES_JWT_MESSAGE
    now = int(time.time())
    expired_payload = {
        "sub": str(uuid.uuid4()),
        "role": "CAREGIVER",
        "iat": now - 120,
        "exp": now - 60,
    }
    token = jwt.encode(expired_payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token)


def test_decode_access_token_rejects_bad_signature():
    assert settings.is_jwt_configured, REQUIRES_JWT_MESSAGE
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "CAREGIVER"},
        "a-completely-different-secret-key",
        algorithm=settings.jwt_algorithm,
    )

    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token)


def test_decode_access_token_rejects_malformed_token():
    with pytest.raises(jwt.DecodeError):
        decode_access_token("this-is-not-a-jwt-at-all")
