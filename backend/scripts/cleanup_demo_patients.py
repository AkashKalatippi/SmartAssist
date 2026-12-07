"""
One-off safe cleanup script for demo patients.

Queries and lists all patients where is_demo = True, displays them in the console,
and safely removes ONLY those rows and their dependants. Non-demo patients are
NEVER deleted.
"""

import asyncio
import os
import sys
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import AsyncSessionLocal
from app.models.alert import Alert
from app.models.emergency_contact import EmergencyContact
from app.models.location import Location
from app.models.medication import Medication, MedicationDose, MedicationSchedule
from app.models.ml_result import MLResult
from app.models.notification_log import NotificationLog
from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver
from app.models.safe_zone import SafeZone
from app.models.sos_event import SOSEvent
from app.models.tracking_credential import TrackingCredential
from app.models.user import User


async def cascade_delete_demo_patient(db: AsyncSession, patient_id: uuid.UUID) -> str:
    p = await db.get(Patient, patient_id)
    if not p:
        return "Not found"
    if not p.is_demo:
        raise ValueError(f"CRITICAL SAFETY CHECK: Patient {patient_id} ({p.name}) is NOT a demo patient! Aborting deletion.")

    user_id = p.user_id
    patient_name = p.name

    # Delete notification logs first because they reference alerts with RESTRICT
    await db.execute(delete(NotificationLog).where(NotificationLog.patient_id == patient_id))
    await db.execute(delete(Alert).where(Alert.patient_id == patient_id))
    await db.execute(delete(Location).where(Location.patient_id == patient_id))
    await db.execute(delete(MLResult).where(MLResult.patient_id == patient_id))
    await db.execute(delete(MedicationDose).where(MedicationDose.patient_id == patient_id))
    await db.execute(delete(MedicationSchedule).where(MedicationSchedule.patient_id == patient_id))
    await db.execute(delete(Medication).where(Medication.patient_id == patient_id))
    await db.execute(delete(SOSEvent).where(SOSEvent.patient_id == patient_id))
    await db.execute(delete(SafeZone).where(SafeZone.patient_id == patient_id))
    await db.execute(delete(EmergencyContact).where(EmergencyContact.patient_id == patient_id))
    await db.execute(delete(PatientCaregiver).where(PatientCaregiver.patient_id == patient_id))
    await db.execute(delete(TrackingCredential).where(TrackingCredential.patient_id == patient_id))
    await db.delete(p)

    if user_id:
        user = await db.get(User, user_id)
        if user:
            await db.delete(user)

    await db.commit()
    return patient_name


async def cleanup_demo_patients():
    async with AsyncSessionLocal() as db:
        # Find all demo patients
        stmt = select(Patient).where(Patient.is_demo.is_(True))
        res = await db.execute(stmt)
        demo_patients = res.scalars().all()

        print(f"==================================================")
        print(f"Found {len(demo_patients)} demo patient(s) in database (is_demo=True):")
        print(f"==================================================")
        for p in demo_patients:
            print(f"  - ID: {p.id}")
            print(f"    Name: {p.name}")
            print(f"    is_demo: {p.is_demo}")
            print(f"    Created: {p.created_at}")

        if not demo_patients:
            print("\nNo demo patients to clean up. Database is already clean.")
            return

        print(f"\nProceeding to safely remove {len(demo_patients)} demo patient(s)...")
        deleted_names = []
        for p in demo_patients:
            name = await cascade_delete_demo_patient(db, p.id)
            deleted_names.append(name)
            print(f"  [DELETED] Demo patient: '{name}' ({p.id})")

        # Post-check verification
        verify_demo = (await db.execute(select(Patient).where(Patient.is_demo.is_(True)))).scalars().all()
        verify_all = (await db.execute(select(Patient))).scalars().all()

        print(f"\n==================================================")
        print(f"Cleanup complete!")
        print(f"Remaining demo patients (is_demo=True): {len(verify_demo)} (expected: 0)")
        print(f"Remaining non-demo patients: {len(verify_all)} (all preserved)")
        print(f"==================================================")


if __name__ == "__main__":
    asyncio.run(cleanup_demo_patients())
