"""
Firebase Cloud Messaging (FCM) sender service using FCM HTTP v1 API.
Zero external heavy dependencies: leverages existing pyjwt and httpx.
Gracefully dormant if FIREBASE_SERVICE_ACCOUNT_PATH or FIREBASE_SERVICE_ACCOUNT_JSON is not configured.
"""

import json
import logging
import os
import time
from typing import Any
import uuid

import httpx
import jwt
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.device_token import DeviceToken

logger = logging.getLogger("smartassist.fcm")

_cached_access_token: str | None = None
_cached_token_expires_at: float = 0.0


def _load_service_account_dict() -> dict[str, Any] | None:
    if settings.firebase_service_account_json:
        try:
            return json.loads(settings.firebase_service_account_json)
        except Exception as e:
            logger.warning("Failed to parse FIREBASE_SERVICE_ACCOUNT_JSON: %s", e)
            return None

    if settings.firebase_service_account_path:
        if os.path.exists(settings.firebase_service_account_path):
            try:
                with open(settings.firebase_service_account_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning("Failed to read FIREBASE_SERVICE_ACCOUNT_PATH: %s", e)
                return None
    return None


async def _get_fcm_access_token(service_account: dict[str, Any]) -> str | None:
    global _cached_access_token, _cached_token_expires_at
    now = time.time()
    if _cached_access_token and now < (_cached_token_expires_at - 60):
        return _cached_access_token

    client_email = service_account.get("client_email")
    private_key = service_account.get("private_key")
    token_uri = service_account.get("token_uri", "https://oauth2.googleapis.com/token")

    if not client_email or not private_key:
        logger.warning("Invalid Firebase service account: missing client_email or private_key")
        return None

    payload = {
        "iss": client_email,
        "sub": client_email,
        "aud": token_uri,
        "iat": int(now),
        "exp": int(now + 3600),
        "scope": "https://www.googleapis.com/auth/firebase.messaging",
    }

    try:
        assertion = jwt.encode(payload, private_key, algorithm="RS256")
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                token_uri,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                _cached_access_token = data.get("access_token")
                _cached_token_expires_at = now + data.get("expires_in", 3600)
                return _cached_access_token
            else:
                logger.warning("Google OAuth2 token request failed: %s %s", resp.status_code, resp.text)
                return None
    except Exception as e:
        logger.warning("Error generating FCM access token: %s", e)
        return None


async def send_fcm_notification(
    db: AsyncSession,
    tokens: list[str],
    title: str,
    body: str,
    data: dict[str, str] | None = None,
    channel_id: str = "smartassist_alerts",
) -> dict[str, Any]:
    """
    Sends push notification to the specified device tokens.
    If Firebase is not configured, logs cleanly and returns skipped status.
    If a token is detected as invalid/unregistered, it is automatically marked inactive.
    """
    if not tokens:
        return {"sent": 0, "failed": 0, "skipped": True, "reason": "No tokens"}

    service_account = _load_service_account_dict()
    if not service_account:
        logger.info("FCM push not configured (no service account); skipping push delivery.")
        return {"sent": 0, "failed": 0, "skipped": True, "reason": "Firebase not configured"}

    project_id = service_account.get("project_id")
    if not project_id:
        logger.warning("FCM service account missing project_id.")
        return {"sent": 0, "failed": 0, "skipped": True, "reason": "Missing project_id"}

    access_token = await _get_fcm_access_token(service_account)
    if not access_token:
        return {"sent": 0, "failed": 0, "skipped": True, "reason": "Could not obtain access token"}

    url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    sent = 0
    failed = 0
    invalid_tokens = []

    async with httpx.AsyncClient(timeout=10.0) as client:
        for token in tokens:
            message_payload = {
                "message": {
                    "token": token,
                    "notification": {
                        "title": title,
                        "body": body,
                    },
                    "android": {
                        "priority": "HIGH",
                        "notification": {
                            "channel_id": channel_id,
                            "sound": "default",
                        },
                    },
                    "data": data or {},
                }
            }
            try:
                resp = await client.post(url, headers=headers, json=message_payload)
                if resp.status_code == 200:
                    sent += 1
                else:
                    failed += 1
                    resp_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                    error_status = resp_json.get("error", {}).get("status", "")
                    if resp.status_code == 404 or error_status in ("NOT_FOUND", "UNREGISTERED"):
                        invalid_tokens.append(token)
            except Exception as e:
                logger.warning("Failed sending FCM message to token: %s", e)
                failed += 1

    if invalid_tokens:
        logger.info("Deactivating %d invalid FCM tokens.", len(invalid_tokens))
        await db.execute(
            update(DeviceToken)
            .where(DeviceToken.token.in_(invalid_tokens))
            .values(is_active=False)
        )
        await db.flush()

    return {"sent": sent, "failed": failed, "skipped": False}
