"""
N4 Tests: Unified Login, Superuser CLI, Admin RBAC Matrix, Safeguards, Export, and Audit Log.
"""

import uuid
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.audit_log import AdminSession, AuditLog
from app.models.user import User, UserRole
from app.scripts.create_superuser import create_or_update_superuser


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


async def test_superuser_cli_refuses_weak_and_is_idempotent():
    with pytest.raises(ValueError, match="12 characters"):
        await create_or_update_superuser(f"weak-{uuid.uuid4()}@example.com", "short123")

    email = f"n4-su-{uuid.uuid4()}@example.com"
    u1, gen1 = await create_or_update_superuser(email, None)
    assert u1.role == UserRole.ADMIN
    assert u1.must_change_password is True
    assert gen1 and len(gen1) >= 16

    # Idempotent update
    u2, _ = await create_or_update_superuser(email, "StrongAdminPass!234")
    assert u2.id == u1.id

    async with AsyncSessionLocal() as db:
        await db.execute(delete(User).where(User.id == u1.id))
        await db.commit()


async def test_unified_login_and_admin_rbac_safeguards_audit_export(client):
    admin_email = f"n4-adm-{uuid.uuid4()}@example.com"
    admin_pwd = "StrongAdminPass!234"
    admin_user, _ = await create_or_update_superuser(admin_email, admin_pwd)

    cg_email = f"n4-cg-{uuid.uuid4()}@example.com"
    await client.post(
        "/api/auth/register",
        json={"name": "N4 Caregiver", "email": cg_email, "password": "Password123!"},
    )

    try:
        # 1. Unified login works for caregiver, rejects ADMIN
        u_cg = await client.post(
            "/api/auth/unified/login",
            json={"email": cg_email, "password": "Password123!"},
        )
        assert u_cg.status_code == 200
        assert u_cg.json()["role"] == "CAREGIVER"
        cg_tok = u_cg.json()["access_token"]

        u_adm = await client.post(
            "/api/auth/unified/login",
            json={"email": admin_email, "password": admin_pwd},
        )
        assert u_adm.status_code == 401

        # 2. Admin routes reject anonymous & caregiver
        assert (await client.get("/api/admin/stats")).status_code == 401
        assert (await client.get("/api/admin/stats", headers={"Authorization": f"Bearer {cg_tok}"})).status_code in (401, 403)
        assert (await client.get("/api/admin/users", headers={"Authorization": f"Bearer {cg_tok}"})).status_code in (401, 403)

        # 3. Admin login succeeds
        adm_login = await client.post(
            "/api/auth/admin/login",
            json={"email": admin_email, "password": admin_pwd},
        )
        assert adm_login.status_code == 200, adm_login.text
        assert adm_login.json()["role"] == "ADMIN"
        adm_tok = adm_login.json()["access_token"]
        adm_headers = {"Authorization": f"Bearer {adm_tok}"}

        # 4. Stats, users, patients, live-map, settings, export
        stats = await client.get("/api/admin/stats", headers=adm_headers)
        assert stats.status_code == 200
        assert stats.json()["database_ok"] is True

        users_res = await client.get("/api/admin/users", headers=adm_headers)
        assert users_res.status_code == 200
        # No password_hash exposed
        assert "password_hash" not in users_res.text

        # Self-delete / self-deactivate safeguards
        self_del = await client.delete(f"/api/admin/users/{admin_user.id}", headers=adm_headers)
        assert self_del.status_code == 400
        self_deact = await client.patch(
            f"/api/admin/users/{admin_user.id}",
            json={"is_active": False},
            headers=adm_headers,
        )
        assert self_deact.status_code == 400

        # Settings update
        set_res = await client.patch(
            "/api/admin/settings",
            json={"sos_cancel_window_seconds": 12},
            headers=adm_headers,
        )
        assert set_res.status_code == 200
        assert set_res.json()["sos_cancel_window_seconds"] == 12

        # Export CSV
        exp = await client.get("/api/admin/export?resource=users&format=csv", headers=adm_headers)
        assert exp.status_code == 200
        assert "email" in exp.text

        # Audit logs recorded
        logs = await client.get("/api/admin/audit-logs", headers=adm_headers)
        assert logs.status_code == 200
        actions = [item["action"] for item in logs.json()["items"]]
        assert "ADMIN_LOGIN" in actions
        assert "ADMIN_UPDATE_SETTINGS" in actions
        assert "ADMIN_EXPORT" in actions

        # Logout revokes token jti
        lo = await client.post("/api/auth/admin/logout", headers=adm_headers)
        assert lo.status_code == 200
        after_lo = await client.get("/api/admin/stats", headers=adm_headers)
        assert after_lo.status_code == 401
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AuditLog).where(AuditLog.actor_email.in_([admin_email, cg_email])))
            await db.execute(delete(AdminSession).where(AdminSession.user_id == admin_user.id))
            await db.execute(delete(User).where(User.email.in_([admin_email, cg_email])))
            await db.commit()
