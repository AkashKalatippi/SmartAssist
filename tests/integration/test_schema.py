"""
Verifies the migrated Neon schema matches the SQLAlchemy models: the
tables and the unique constraint that prevents duplicate
caregiver-patient assignments actually exist and are enforced by the
database — not just assumed from the model definitions.

Like tests/integration/test_database.py, these tests require a real,
migrated DATABASE_URL and fail clearly (not silently) if it is
missing. Any rows these tests write are rolled back, never committed.
"""

import uuid

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver
from app.models.user import User, UserRole

REQUIRES_DB_MESSAGE = (
    "DATABASE_URL is not set in backend/.env. These tests require a "
    "real, migrated Neon database; they do not fake success."
)

EXPECTED_TABLES = {
    "users",
    "patients",
    "patient_caregivers",
    "emergency_contacts",
    "locations",
    "safe_zones",
    "alerts",
    "ml_results",
    "notification_logs",
}


async def test_all_nine_application_tables_exist():
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    def _get_tables(sync_conn):
        return set(inspect(sync_conn).get_table_names())

    async with engine.connect() as conn:
        tables = await conn.run_sync(_get_tables)

    assert EXPECTED_TABLES.issubset(tables)


async def test_patient_caregiver_unique_constraint_exists():
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    def _get_unique_constraints(sync_conn):
        return inspect(sync_conn).get_unique_constraints("patient_caregivers")

    async with engine.connect() as conn:
        constraints = await conn.run_sync(_get_unique_constraints)

    names = {c["name"] for c in constraints}
    assert "uq_patient_caregivers_user_patient" in names


async def test_duplicate_patient_caregiver_assignment_is_rejected():
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    async with AsyncSessionLocal() as session:
        try:
            user = User(
                name="Schema Test Caregiver",
                email=f"schema-test-{uuid.uuid4()}@example.com",
                password_hash="not-a-real-hash",
                role=UserRole.CAREGIVER,
            )
            patient = Patient(name="Schema Test Patient")
            session.add_all([user, patient])
            await session.flush()

            session.add(PatientCaregiver(user_id=user.id, patient_id=patient.id))
            await session.flush()

            session.add(PatientCaregiver(user_id=user.id, patient_id=patient.id))
            with pytest.raises(IntegrityError):
                await session.flush()
        finally:
            # Never commit: this rolls back every row created above,
            # including the valid first assignment, so no test data
            # is left behind in Neon.
            await session.rollback()


async def test_location_indexes_and_timezone():
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    def _inspect_indexes(sync_conn):
        insp = inspect(sync_conn)
        indexes = insp.get_indexes("locations")
        columns = insp.get_columns("locations")
        return indexes, columns

    async with engine.connect() as conn:
        indexes, columns = await conn.run_sync(_inspect_indexes)

    index_names = {idx["name"] for idx in indexes}
    assert "ix_locations_patient_timestamp" in index_names

    col_map = {c["name"]: c for c in columns}
    assert "timestamp" in col_map
    assert col_map["timestamp"]["type"].timezone is True


async def test_tracking_credentials_active_partial_index():
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    def _inspect_cred_indexes(sync_conn):
        return inspect(sync_conn).get_indexes("tracking_credentials")

    async with engine.connect() as conn:
        indexes = await conn.run_sync(_inspect_cred_indexes)

    names = {idx["name"] for idx in indexes}
    assert "uq_tracking_credentials_active_patient" in names

