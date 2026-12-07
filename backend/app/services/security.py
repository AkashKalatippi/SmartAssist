"""
Password hashing, JWT creation/verification, and patient tracking
credential generation/hashing.

Nothing else in the application should hash a password, verify one,
encode/decode a JWT, or generate/hash a tracking token directly —
always go through this module, so the algorithm and configuration are
defined in exactly one place.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerifyMismatchError

from app.core.config import settings

# 256 bits of randomness for the patient tracking credential — large
# enough to make guessing infeasible, url-safe so it can appear in a
# query parameter without escaping.
_TRACKING_TOKEN_BYTES = 32

# Argon2 with the library's own secure default parameters (time cost,
# memory cost, parallelism) — there is no documented, tested reason
# for this project to override them.
_password_hasher = PasswordHasher()


def hash_password(plain_password: str) -> str:
    """Hash a password for storage. Never store the plain value."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Check a plain password against a stored hash. Never logs either value."""
    try:
        _password_hasher.verify(password_hash, plain_password)
        return True
    except (VerifyMismatchError, InvalidHash):
        return False


def create_access_token(
    user_id: uuid.UUID,
    role: str,
    *,
    audience: str | None = None,
    jti: str | None = None,
    expires_minutes: int | None = None,
) -> str:
    """
    Create a signed access token carrying only the minimum identity
    needed to authenticate later requests: user id, role, and
    expiration. Never put a password hash or any patient data here.
    """
    now = datetime.now(timezone.utc)
    ttl = expires_minutes if expires_minutes is not None else settings.jwt_access_token_expire_minutes
    expires_at = now + timedelta(minutes=ttl)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": expires_at,
    }
    if audience:
        payload["aud"] = audience
    if jti:
        payload["jti"] = jti
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, *, expected_audience: str | None = None) -> dict[str, Any]:
    """
    Decode and verify a token's signature, expiration, and optional audience.
    """
    if expected_audience:
        return jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            audience=expected_audience,
        )
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"verify_aud": False},
    )


def verify_totp(secret_b32: str, code: str, *, window: int = 1) -> bool:
    """RFC 6238 TOTP verification using stdlib HMAC-SHA1."""
    clean_code = (code or "").strip().replace(" ", "")
    if len(clean_code) != 6 or not clean_code.isdigit():
        return False
    try:
        key = base64.b32decode(secret_b32.strip().upper(), casefold=True)
    except Exception:
        return False
    counter = int(time.time() // 30)
    for offset in range(-window, window + 1):
        msg = struct.pack(">Q", counter + offset)
        digest = hmac.new(key, msg, hashlib.sha1).digest()
        pos = digest[-1] & 0x0F
        truncated = struct.unpack(">I", digest[pos : pos + 4])[0] & 0x7FFFFFFF
        otp = f"{truncated % 1000000:06d}"
        if hmac.compare_digest(otp, clean_code):
            return True
    return False


def generate_tracking_token() -> str:
    """
    A cryptographically secure random credential for a patient's
    tracking page — unrelated to passwords and JWTs. Not derived from
    the patient's id or any other predictable data.
    """
    return secrets.token_urlsafe(_TRACKING_TOKEN_BYTES)


def hash_tracking_token(raw_token: str) -> str:
    """
    A fast cryptographic hash (SHA-256), deliberately not a slow
    password-hashing algorithm like the Argon2 used above: a tracking
    token is a high-entropy random secret, not a low-entropy
    user-chosen password, so a slow hash's brute-force resistance
    isn't the relevant threat model here, and every location
    submission needs a cheap hash-and-look-up rather than a
    deliberately expensive one.
    """
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
