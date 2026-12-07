"""
Demo Data Seeder & Simulator for Development Mode.

Creates 5 realistic demo patients with safe zones near DEMO_CENTER_LAT/LNG,
linked to a caregiver account, and allows simulation of GPS points (walk, drift outside, stale).
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
import random
import sys
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

# Add backend directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models.alert import Alert
from app.models.emergency_contact import EmergencyContact
from app.models.location import Location
from app.models.medication import Medication, MedicationDose, MedicationSchedule
from app.models.ml_result import MLResult
from app.models.notification_log import NotificationLog
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.safe_zone import SafeZone
from app.models.sos_event import SOSEvent
from app.models.tracking_credential import TrackingCredential
from app.models.user import User, UserRole
from app.services.geo import to_decimal
from app.services import geofence_service, tracking_service
from app.services.auth_service import normalize_email
from app.services.security import hash_password

DEMO_PATIENTS_INFO = [
    {
        "name": "Aarav Sharma (Demo)",
        "email_prefix": "aarav.sharma",
        "radius": 400.0,
        "behavior": "inside", # stays safely inside zone
        "offset": (0.001, 0.001),
        "phone": "+91 98765 43210",
        "emergency_name": "Priya Sharma",
        "emergency_phone": "+91 98765 43211",
    },
    {
        "name": "Sunita Devi (Demo)",
        "email_prefix": "sunita.devi",
        "radius": 300.0,
        "behavior": "drift_outside", # will drift outside zone to trigger alert
        "offset": (-0.001, 0.001),
        "phone": "+91 98765 43220",
        "emergency_name": "Rohan Devi",
        "emergency_phone": "+91 98765 43221",
    },
    {
        "name": "Rajesh Patel (Demo)",
        "email_prefix": "rajesh.patel",
        "radius": 500.0,
        "behavior": "stale", # location reported 10 mins ago (stale)
        "offset": (0.002, -0.001),
        "phone": "+91 98765 43230",
        "emergency_name": "Ananya Patel",
        "emergency_phone": "+91 98765 43231",
    },
    {
        "name": "Lakshmi Narayanan (Demo)",
        "email_prefix": "lakshmi.narayanan",
        "radius": 350.0,
        "behavior": "inside",
        "offset": (-0.002, -0.002),
        "phone": "+91 98765 43240",
        "emergency_name": "Karthik Narayanan",
        "emergency_phone": "+91 98765 43241",
    },
    {
        "name": "Devendra Kumar (Demo)",
        "email_prefix": "devendra.kumar",
        "radius": 450.0,
        "behavior": "never_reported", # no location reported yet
        "offset": (0.000, 0.003),
        "phone": "+91 98765 43250",
        "emergency_name": "Meera Kumar",
        "emergency_phone": "+91 98765 43251",
    },
]


async def seed_demo_patients(db: AsyncSession, caregiver_id: uuid.UUID) -> list[dict]:
    """
    Seeds 5 demo patients for the specified caregiver.
    Returns summary list with patient details and login credentials.
    """
    if settings.environment != "development":
        raise PermissionError("Demo data is strictly restricted to development mode.")

    center_lat = settings.demo_center_lat
    center_lng = settings.demo_center_lng
    password = settings.demo_default_password
    now = datetime.now(timezone.utc)

    results = []

    for idx, info in enumerate(DEMO_PATIENTS_INFO, 1):
        email = f"demo.{info['email_prefix']}@example.test"

        # If already exists, delete old demo patient to ensure clean idempotent seed
        existing_user = await db.execute(select(User).where(User.email == email))
        old_user = existing_user.scalar_one_or_none()
        if old_user:
            # find patient
            p_res = await db.execute(select(Patient).where(Patient.user_id == old_user.id))
            old_p = p_res.scalar_one_or_none()
            if old_p:
                await delete_demo_patient(db, old_p.id)
            await db.delete(old_user)
            await db.commit()

        # 1. Create Patient User account
        user = User(
            name=info["name"],
            email=email,
            password_hash=hash_password(password),
            phone=info["phone"],
            role=UserRole.PATIENT,
        )
        db.add(user)
        await db.flush()

        # 2. Create Patient row
        patient = Patient(
            name=info["name"],
            phone=info["phone"],
            user_id=user.id,
            is_demo=True,
            status=PatientStatus.ACTIVE,
        )
        db.add(patient)
        await db.flush()

        # 3. Link caregiver
        db.add(PatientCaregiver(user_id=caregiver_id, patient_id=patient.id, is_active=True))

        # 4. Safe Zone
        zone_lat = center_lat + info["offset"][0]
        zone_lng = center_lng + info["offset"][1]
        safe_zone = SafeZone(
            patient_id=patient.id,
            name=f"{info['name'].split()[0]}'s Home Area",
            latitude=Decimal(str(round(zone_lat, 6))),
            longitude=Decimal(str(round(zone_lng, 6))),
            radius_meters=Decimal(str(info["radius"])),
            is_active=True,
        )
        db.add(safe_zone)

        # 5. Emergency Contact
        contact = EmergencyContact(
            patient_id=patient.id,
            contact_name=info["emergency_name"],
            phone=info["emergency_phone"],
            priority=1,
            is_active=True,
        )
        db.add(contact)

        # 6. Issue tracking credential
        cred, raw_token = await tracking_service.create_tracking_credential(db, patient.id)
        await db.flush()

        # 7. Initial location points based on behavior
        behavior = info["behavior"]
        if behavior == "inside":
            # Add 3 recent locations inside safe zone
            for i in range(3):
                ts = now - timedelta(minutes=(3 - i) * 2)
                loc = Location(
                    patient_id=patient.id,
                    latitude=to_decimal(zone_lat + random.uniform(-0.0003, 0.0003)),
                    longitude=to_decimal(zone_lng + random.uniform(-0.0003, 0.0003)),
                    accuracy=to_decimal(8.5),
                    speed=to_decimal(1.2),
                    timestamp=ts,
                )
                db.add(loc)
            await db.flush()
            await geofence_service.evaluate_and_handle_geofence_transition(db, patient.id, loc)

        elif behavior == "drift_outside":
            # Points starting inside, then moving ~1000m outside safe zone
            ts1 = now - timedelta(minutes=5)
            loc1 = Location(
                patient_id=patient.id,
                latitude=to_decimal(zone_lat),
                longitude=to_decimal(zone_lng),
                accuracy=to_decimal(6.0),
                timestamp=ts1,
            )
            db.add(loc1)

            ts2 = now
            # 0.01 degrees is ~1.1km outside zone
            outside_lat = zone_lat + 0.010
            outside_lng = zone_lng + 0.010
            loc2 = Location(
                patient_id=patient.id,
                latitude=to_decimal(outside_lat),
                longitude=to_decimal(outside_lng),
                accuracy=to_decimal(12.0),
                speed=to_decimal(4.5),
                timestamp=ts2,
            )
            db.add(loc2)
            await db.flush()
            # This triggers the GEOFENCE_EXIT alert and caregiver notification!
            await geofence_service.evaluate_and_handle_geofence_transition(db, patient.id, loc2)

        elif behavior == "stale":
            # Location from 15 minutes ago (> 120s stale threshold)
            stale_ts = now - timedelta(minutes=15)
            loc = Location(
                patient_id=patient.id,
                latitude=to_decimal(zone_lat),
                longitude=to_decimal(zone_lng),
                accuracy=to_decimal(10.0),
                timestamp=stale_ts,
            )
            db.add(loc)
            await db.flush()

        await db.commit()
        await db.refresh(patient)

        results.append({
            "patient_id": str(patient.id),
            "name": patient.name,
            "email": email,
            "password": password,
            "behavior": behavior,
            "safe_zone": {
                "name": safe_zone.name,
                "lat": float(safe_zone.latitude),
                "lng": float(safe_zone.longitude),
                "radius": float(safe_zone.radius_meters),
            },
        })

    return results


async def delete_demo_patient(db: AsyncSession, patient_id: uuid.UUID) -> None:
    """Cascade deletes all data for a single demo patient."""
    p = await db.get(Patient, patient_id)
    if not p or not p.is_demo:
        return

    user_id = p.user_id

    # Dependent rows - notification logs must be deleted before alerts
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


async def remove_all_demo_data(db: AsyncSession, caregiver_id: uuid.UUID) -> int:
    """Removes only is_demo=True patients assigned to this caregiver and dependent data."""
    if settings.environment != "development":
        raise PermissionError("Demo data removal is only allowed in development mode.")

    stmt = (
        select(Patient)
        .join(PatientCaregiver, PatientCaregiver.patient_id == Patient.id)
        .where(PatientCaregiver.user_id == caregiver_id, Patient.is_demo.is_(True))
    )
    res = await db.execute(stmt)
    demo_patients = res.scalars().all()

    count = len(demo_patients)
    for p in demo_patients:
        await delete_demo_patient(db, p.id)

    return count


async def simulate_gps_tick(db: AsyncSession, caregiver_id: uuid.UUID) -> list[dict]:
    """
    Appends a new GPS point to each demo patient to simulate live movement.
    Routes points through the real evaluate_and_handle_geofence_transition code path.
    """
    if settings.environment != "development":
        raise PermissionError("GPS simulation is restricted to development mode.")

    stmt = (
        select(Patient)
        .join(PatientCaregiver, PatientCaregiver.patient_id == Patient.id)
        .where(PatientCaregiver.user_id == caregiver_id, Patient.is_demo.is_(True))
    )
    res = await db.execute(stmt)
    patients = res.scalars().all()

    now = datetime.now(timezone.utc)
    updated = []

    for patient in patients:
        latest = await tracking_service.get_latest_location(db, patient.id)
        if latest is None:
            # First location
            lat = settings.demo_center_lat + random.uniform(-0.001, 0.001)
            lng = settings.demo_center_lng + random.uniform(-0.001, 0.001)
        else:
            # Small random walk step (~15 meters)
            dlat = random.uniform(-0.00015, 0.00015)
            dlng = random.uniform(-0.00015, 0.00015)
            lat = float(latest.latitude) + dlat
            lng = float(latest.longitude) + dlng

        loc = Location(
            patient_id=patient.id,
            latitude=to_decimal(lat),
            longitude=to_decimal(lng),
            accuracy=to_decimal(random.uniform(5.0, 15.0)),
            speed=to_decimal(random.uniform(0.5, 3.5)),
            timestamp=now,
        )
        db.add(loc)
        await db.commit()

        status = await geofence_service.evaluate_and_handle_geofence_transition(db, patient.id, loc)
        updated.append({"patient_id": str(patient.id), "lat": lat, "lng": lng, "status": status.value})

    return updated


if __name__ == "__main__":
    async def main():
        print(f"Demo Seeder running (ENV={settings.environment})...")
        async with AsyncSessionLocal() as session:
            # Find first caregiver
            c_res = await session.execute(
                select(User).where(User.role == UserRole.CAREGIVER, User.is_active.is_(True)).limit(1)
            )
            caregiver = c_res.scalar_one_or_none()
            if not caregiver:
                print("No active caregiver found in database. Please register a caregiver first.")
                return

            print(f"Seeding demo patients for caregiver: {caregiver.name} ({caregiver.email})...")
            created = await seed_demo_patients(session, caregiver.id)
            print("\nSuccessfully seeded 5 demo patients!")
            print("=" * 60)
            for p in created:
                print(f"Name:     {p['name']}")
                print(f"Email:    {p['email']}")
                print(f"Password: {p['password']}")
                print(f"Behavior: {p['behavior']}")
                print(f"SafeZone: {p['safe_zone']['name']} (radius {p['safe_zone']['radius']}m)")
                print("-" * 60)

    asyncio.run(main())
