"""
Transport Mode & Velocity Service:
Detects motorized vehicle transit, overspeed conditions, and movement classification
(STATIONARY, WALKING, RUNNING, BIKE_OR_TWO_WHEELER, CAR_OR_BUS, TRAIN_OR_FAST)
using Haversine GPS speed, accuracy glitch filtering, and rolling median smoothing.
"""

from __future__ import annotations

import math
import statistics
import uuid
from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.alert_registry import AlertType
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.location import Location
from app.services import alert_service, notification_service

# Constants & Thresholds
GLITCH_MAX_SPEED_MPS = 30.0  # 108 km/h jump with poor accuracy is a GPS glitch
GLITCH_MAX_ACCURACY_METERS = 50.0
MIN_DT_SECONDS = 1.0

VEHICLE_SPEED_THRESHOLD_KMH = 25.0  # Speed > 25 km/h for >= 2 points triggers VEHICLE_TRAVEL
OVERSPEED_THRESHOLD_KMH = 80.0  # Speed > 80 km/h triggers OVERSPEED alert
CLEAR_WALKING_THRESHOLD_KMH = 6.0  # Speed < 6 km/h for >= 2 points clears vehicle alert


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Computes great circle distance between two points in meters."""
    r = 6371000.0  # Earth radius in meters
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return r * c


def compute_point_speed_mps(
    loc1: Location, loc2: Location
) -> float | None:
    """
    Computes speed between two chronological points (loc1 earlier, loc2 later) in m/s.
    Filters out GPS teleportation glitches with high error margins.
    """
    dt = (loc2.timestamp - loc1.timestamp).total_seconds()
    if dt < MIN_DT_SECONDS:
        return None

    dist = haversine_meters(
        float(loc1.latitude),
        float(loc1.longitude),
        float(loc2.latitude),
        float(loc2.longitude),
    )
    speed = dist / dt

    # Glitch rejection: sudden spike > 30 m/s with poor accuracy (> 50m)
    loc2_acc = float(loc2.accuracy) if loc2.accuracy is not None else None
    loc1_acc = float(loc1.accuracy) if loc1.accuracy is not None else None
    worst_acc = max(loc1_acc or 0.0, loc2_acc or 0.0)

    if speed > GLITCH_MAX_SPEED_MPS and (worst_acc > GLITCH_MAX_ACCURACY_METERS or worst_acc == 0.0):
        return None

    return speed


def rolling_median_filter(values: Sequence[float], window_size: int = 3) -> float:
    """Calculates median over a rolling window of recent values."""
    if not values:
        return 0.0
    recent = list(values)[-window_size:]
    return statistics.median(recent)


def classify_transport_mode(speed_kmh: float) -> str:
    """
    Classifies movement mode by speed band:
    < 0.5 km/h: STATIONARY
    0.5 - 6.0 km/h: WALKING
    6.0 - 15.0 km/h: RUNNING
    15.0 - 30.0 km/h: BIKE_OR_TWO_WHEELER
    30.0 - 100.0 km/h: CAR_OR_BUS
    > 100.0 km/h: TRAIN_OR_FAST
    """
    if speed_kmh < 0.5:
        return "STATIONARY"
    if speed_kmh < 6.0:
        return "WALKING"
    if speed_kmh < 15.0:
        return "RUNNING"
    if speed_kmh < 30.0:
        return "BIKE_OR_TWO_WHEELER"
    if speed_kmh <= 100.0:
        return "CAR_OR_BUS"
    return "TRAIN_OR_FAST"


async def evaluate_transport_alerts(
    db: AsyncSession, patient_id: uuid.UUID, latest_location: Location
) -> tuple[str, float]:
    """
    Evaluates vehicle transit and overspeed risk on new location submission.
    Returns (transport_mode, smoothed_speed_kmh).
    """
    # Fetch last 5 location points for this patient
    stmt = (
        select(Location)
        .where(Location.patient_id == patient_id)
        .order_by(Location.timestamp.desc())
        .limit(5)
    )
    result = await db.execute(stmt)
    recent_desc = list(result.scalars().all())

    if len(recent_desc) < 2:
        # Single point: fallback to device-reported speed or stationary
        dev_speed_kmh = (
            float(latest_location.speed) * 3.6
            if latest_location.speed is not None
            else 0.0
        )
        mode = classify_transport_mode(dev_speed_kmh)
        return mode, dev_speed_kmh

    # Chronological points: oldest to newest
    chronological = list(reversed(recent_desc))

    # Compute step speeds
    speeds_mps: list[float] = []
    for i in range(len(chronological) - 1):
        s = compute_point_speed_mps(chronological[i], chronological[i + 1])
        if s is not None:
            speeds_mps.append(s)
        elif chronological[i + 1].speed is not None:
            speeds_mps.append(float(chronological[i + 1].speed))

    if not speeds_mps:
        # Fallback to device speed
        smoothed_kmh = (
            float(latest_location.speed) * 3.6
            if latest_location.speed is not None
            else 0.0
        )
    else:
        smoothed_mps = rolling_median_filter(speeds_mps, window_size=3)
        smoothed_kmh = round(smoothed_mps * 3.6, 1)

    transport_mode = classify_transport_mode(smoothed_kmh)
    now = datetime.now(timezone.utc)
    lat = float(latest_location.latitude)
    lon = float(latest_location.longitude)

    # 1. VEHICLE_TRAVEL Alert Check (>= 2 consecutive intervals above 25 km/h)
    recent_speeds_kmh = [s * 3.6 for s in speeds_mps[-2:]]
    is_sustained_vehicle = (
        len(recent_speeds_kmh) >= 2
        and all(sp > VEHICLE_SPEED_THRESHOLD_KMH for sp in recent_speeds_kmh)
    )

    existing_vehicle_alert = await alert_service.get_active_alert(
        db, patient_id, AlertType.VEHICLE_TRAVEL.value
    )

    if is_sustained_vehicle:
        if existing_vehicle_alert is None:
            alert = await alert_service.create_alert(
                db,
                patient_id=patient_id,
                alert_type=AlertType.VEHICLE_TRAVEL.value,
                severity=AlertSeverity.HIGH,
                reason=f"Patient detected moving in a motorized vehicle/bus at {smoothed_kmh:.1f} km/h.",
                latitude=lat,
                longitude=lon,
                occurred_at=now,
                related_risk_event=None,
            )
            await db.commit()
            await notification_service.notify_caregivers_of_alert(
                db,
                alert,
                message=f"🚗 Patient entered motorized transit ({smoothed_kmh:.1f} km/h).",
            )
    else:
        # Auto-resolve if speed drops back down to walking/stationary for >= 2 points
        is_sustained_walking = (
            len(recent_speeds_kmh) >= 2
            and all(sp < CLEAR_WALKING_THRESHOLD_KMH for sp in recent_speeds_kmh)
        )
        if existing_vehicle_alert and is_sustained_walking:
            existing_vehicle_alert.status = AlertStatus.RESOLVED
            existing_vehicle_alert.resolved_at = now
            await db.commit()

    # 2. OVERSPEED Alert Check (> 80 km/h)
    existing_overspeed_alert = await alert_service.get_active_alert(
        db, patient_id, AlertType.OVERSPEED.value
    )

    if smoothed_kmh > OVERSPEED_THRESHOLD_KMH:
        if existing_overspeed_alert is None:
            alert = await alert_service.create_alert(
                db,
                patient_id=patient_id,
                alert_type=AlertType.OVERSPEED.value,
                severity=AlertSeverity.CRITICAL,
                reason=f"Patient traveling at excessive speed ({smoothed_kmh:.1f} km/h).",
                latitude=lat,
                longitude=lon,
                occurred_at=now,
                related_risk_event=None,
            )
            await db.commit()
            await notification_service.notify_caregivers_of_alert(
                db,
                alert,
                message=f"⚡ High speed alert: Patient moving at {smoothed_kmh:.1f} km/h.",
            )
    else:
        if existing_overspeed_alert and smoothed_kmh <= OVERSPEED_THRESHOLD_KMH:
            existing_overspeed_alert.status = AlertStatus.RESOLVED
            existing_overspeed_alert.resolved_at = now
            await db.commit()

    return transport_mode, smoothed_kmh


def compute_trail_transport_modes(
    locations: list[Location]
) -> list[tuple[Location, str, float]]:
    """
    Computes smoothed transport mode and speed for an ordered sequence of locations.
    Takes chronological (oldest to newest) locations.
    Returns list of (location, transport_mode, speed_kmh).
    """
    if not locations:
        return []

    results: list[tuple[Location, str, float]] = []
    speeds_mps_window: list[float] = []

    for i, loc in enumerate(locations):
        if i == 0:
            dev_speed = (
                float(loc.speed) * 3.6 if loc.speed is not None else 0.0
            )
            results.append((loc, classify_transport_mode(dev_speed), dev_speed))
            continue

        prev_loc = locations[i - 1]
        step_speed = compute_point_speed_mps(prev_loc, loc)
        if step_speed is not None:
            speeds_mps_window.append(step_speed)
        elif loc.speed is not None:
            speeds_mps_window.append(float(loc.speed))
        else:
            speeds_mps_window.append(0.0)

        smoothed_mps = rolling_median_filter(speeds_mps_window, window_size=3)
        smoothed_kmh = round(smoothed_mps * 3.6, 1)
        mode = classify_transport_mode(smoothed_kmh)
        results.append((loc, mode, smoothed_kmh))

    return results

