"""
N4 Superuser CLI:
  python -m app.scripts.create_superuser

Reads ADMIN_EMAIL / ADMIN_PASSWORD from environment or prompts interactively.
If no password is provided, generates a strong 16-char password and prints it ONCE.
Refuses weak passwords (< 12 characters). Idempotent.
"""

from __future__ import annotations

import asyncio
import getpass
import os
import secrets
import string

from dotenv import load_dotenv
from sqlalchemy import select

load_dotenv(".env")

from app.db.session import AsyncSessionLocal
from app.models.user import User, UserRole
from app.services.auth_service import normalize_email
from app.services.security import hash_password


def _generate_strong_password(length: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_"
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(c.islower() for c in pwd)
            and any(c.isupper() for c in pwd)
            and any(c.isdigit() for c in pwd)
            and any(c in "!@#$%^&*()-_" for c in pwd)
        ):
            return pwd


def _is_strong_password(pwd: str) -> bool:
    if len(pwd) < 12:
        return False
    common = {"password1234", "admin1234567", "123456789012", "changeme1234"}
    return pwd.lower() not in common


async def create_or_update_superuser(email: str, password: str | None = None, name: str = "System Admin") -> tuple[User, str | None]:
    norm_email = normalize_email(email)
    if not norm_email or "@" not in norm_email:
        raise ValueError("Valid ADMIN_EMAIL is required.")

    generated_pwd: str | None = None
    chosen_pwd = password
    if not chosen_pwd:
        chosen_pwd = _generate_strong_password()
        generated_pwd = chosen_pwd
    elif not _is_strong_password(chosen_pwd):
        raise ValueError("Password refused: must be at least 12 characters and non-trivial.")

    async with AsyncSessionLocal() as db:
        existing = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
        if existing:
            existing.role = UserRole.ADMIN
            existing.is_active = True
            existing.password_hash = hash_password(chosen_pwd)
            existing.must_change_password = True
            await db.commit()
            await db.refresh(existing)
            return existing, generated_pwd

        admin = User(
            name=name,
            email=norm_email,
            password_hash=hash_password(chosen_pwd),
            role=UserRole.ADMIN,
            is_active=True,
            must_change_password=True,
        )
        db.add(admin)
        await db.commit()
        await db.refresh(admin)
        return admin, generated_pwd


def main() -> int:
    email = os.getenv("ADMIN_EMAIL", "").strip()
    if not email:
        email = input("Admin email: ").strip()
    password = os.getenv("ADMIN_PASSWORD", "").strip()
    if not password and os.isatty(0):
        entered = getpass.getpass("Admin password (leave empty to auto-generate strong password): ").strip()
        password = entered

    user, generated = asyncio.run(create_or_update_superuser(email, password or None))
    print(f"Superuser ready: {user.email} (role={user.role.value}, must_change_password={user.must_change_password})")
    if generated:
        print("ONE-TIME GENERATED ADMIN PASSWORD (save now; never shown again):")
        print(generated)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
