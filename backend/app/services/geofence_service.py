"""
Geofence evaluation: compares a patient's latest known location
against their active safe zones. Purely a read: this module never
creates alerts, risk records, or notifications — it only answers
"what is the current geographic state," for a later phase to consume.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.location import Location
from app.models.safe_zone import SafeZone
from app.schemas.geofence import GeofenceOverallStatus, GeofenceZoneStatus
from app.services.geo import calculate_distance_meters
from app.services.tracking_service import get_latest_location


async def _get_active_safe_zones(db: AsyncSession, patient_id: uuid.UUID) -> list[SafeZone]:
    result = await db.execute(
        select(SafeZone).where(SafeZone.patient_id == patient_id, SafeZone.is_active.is_(True))
    )
    return list(result.scalars().all())


async def evaluate_geofence(
    db: AsyncSession, patient_id: uuid.UUID
) -> tuple[GeofenceOverallStatus, Location | None, list[tuple[SafeZone, float, GeofenceZoneStatus]]]:
    """
    Returns (overall_status, latest_location, per_zone_results).
    per_zone_results is a list of (safe_zone, distance_meters, status)
    tuples — always empty when there is no location or no active zone,
    per the NO_LOCATION / NO_SAFE_ZONE rules below.

    Rule: distance_meters <= safe_zone.radius_meters -> INSIDE,
    otherwise OUTSIDE. overall_status is INSIDE if at least one active
    zone contains the location, OUTSIDE if active zones exist but none
    do. NO_LOCATION and NO_SAFE_ZONE are their own states, never
    reported as OUTSIDE — an absence of data is not a geographic fact.
    """
    location = await get_latest_location(db, patient_id)
    if location is None:
        return GeofenceOverallStatus.NO_LOCATION, None, []

    active_zones = await _get_active_safe_zones(db, patient_id)
    if not active_zones:
        return GeofenceOverallStatus.NO_SAFE_ZONE, location, []

    patient_lat = float(location.latitude)
    patient_lon = float(location.longitude)

    results: list[tuple[SafeZone, float, GeofenceZoneStatus]] = []
    any_inside = False
    for zone in active_zones:
        distance = calculate_distance_meters(
            patient_lat, patient_lon, float(zone.latitude), float(zone.longitude)
        )
        is_inside = distance <= float(zone.radius_meters)
        any_inside = any_inside or is_inside
        results.append(
            (zone, distance, GeofenceZoneStatus.INSIDE if is_inside else GeofenceZoneStatus.OUTSIDE)
        )

    overall = GeofenceOverallStatus.INSIDE if any_inside else GeofenceOverallStatus.OUTSIDE
    return overall, location, results


def build_geofence_snapshot(
    overall: GeofenceOverallStatus,
    per_zone_results: list[tuple[SafeZone, float, GeofenceZoneStatus]],
    approaching_ratio: float = 0.85,
) -> dict:
    """Computes concise live geofence metadata including approaching-boundary early warning."""
    ratio = max(0.5, min(0.99, float(approaching_ratio or 0.85)))
    if not per_zone_results:
        return {
            "geofence_status": overall.value,
            "approaching_boundary": False,
            "primary_zone_name": None,
            "primary_zone_latitude": None,
            "primary_zone_longitude": None,
            "primary_zone_radius_meters": None,
            "distance_to_primary_zone_meters": None,
            "distance_to_zone_edge_meters": None,
        }

    # Prefer closest containing zone when INSIDE, otherwise closest active zone
    inside_zones = [item for item in per_zone_results if item[2] == GeofenceZoneStatus.INSIDE]
    primary_tuple = min(inside_zones or per_zone_results, key=lambda item: item[1])
    primary_zone, primary_dist, _ = primary_tuple
    edge_distance = round(abs(primary_dist - float(primary_zone.radius_meters)), 1)

    approaching_boundary = False
    if overall == GeofenceOverallStatus.INSIDE and inside_zones:
        approaching_boundary = all(
            (dist / max(1.0, float(z.radius_meters))) >= ratio
            for z, dist, _ in inside_zones
        )

    return {
        "geofence_status": overall.value,
        "approaching_boundary": approaching_boundary,
        "primary_zone_name": primary_zone.name,
        "primary_zone_latitude": float(primary_zone.latitude),
        "primary_zone_longitude": float(primary_zone.longitude),
        "primary_zone_radius_meters": float(primary_zone.radius_meters),
        "distance_to_primary_zone_meters": round(primary_dist, 1),
        "distance_to_zone_edge_meters": edge_distance,
    }


async def evaluate_and_handle_geofence_with_snapshot(
    db: AsyncSession,
    patient_id: uuid.UUID,
    location: Location,
    *,
    now_override: datetime | None = None,
) -> dict:
    """
    N1-C: Transition-based geofence state machine with boundary hysteresis,
    in-place alert/notification updates, configurable reminders, snooze, and
    single return confirmation.
    """
    from sqlalchemy import update
    from app.core.config import settings
    from app.models.alert import Alert, AlertSeverity, AlertStatus
    from app.models.patient import Patient
    from app.models.user_notification import UserNotification
    from app.services import alert_service, notification_service

    patient = await db.get(Patient, patient_id)
    approaching_ratio = float(getattr(patient, "approaching_boundary_ratio", 0.85) or 0.85)

    overall, _loc, per_zone_results = await evaluate_geofence(db, patient_id)
    active_zones = await _get_active_safe_zones(db, patient_id)
    snapshot = build_geofence_snapshot(overall, per_zone_results, approaching_ratio)
    now = now_override or datetime.now(timezone.utc)
    lat_val = float(location.latitude) if location.latitude is not None else None
    lon_val = float(location.longitude) if location.longitude is not None else None
    occurred = location.timestamp if location.timestamp else now

    prev_state = getattr(patient, "last_geofence_state", None) if patient else None
    hyst_m = float(getattr(settings, "geofence_hysteresis_meters", 15.0) or 15.0)

    # Apply spatial + temporal hysteresis at the boundary so GPS jitter does not flip-flop
    effective_overall = overall
    if prev_state == GeofenceOverallStatus.INSIDE.value and overall == GeofenceOverallStatus.OUTSIDE and per_zone_results:
        # If barely outside (within hysteresis buffer), check if previous location was also outside >= hyst_seconds
        min_excess = min(max(0.0, dist - float(z.radius_meters)) for z, dist, _ in per_zone_results)
        if min_excess <= hyst_m:
            prev_res = await db.execute(
                select(Location)
                .where(Location.patient_id == patient_id, Location.id != location.id)
                .order_by(Location.timestamp.desc())
                .limit(1)
            )
            prev_loc = prev_res.scalar_one_or_none()
            prev_was_outside = False
            if prev_loc is not None and active_zones:
                p_lat, p_lon = float(prev_loc.latitude), float(prev_loc.longitude)
                prev_was_outside = all(
                    calculate_distance_meters(p_lat, p_lon, float(z.latitude), float(z.longitude)) > float(z.radius_meters)
                    for z in active_zones
                )
            elapsed_s = (
                abs((occurred - prev_loc.timestamp).total_seconds())
                if prev_loc and prev_loc.timestamp and occurred
                else 0.0
            )
            if not (prev_was_outside and elapsed_s >= float(getattr(settings, "geofence_hysteresis_seconds", 10))):
                effective_overall = GeofenceOverallStatus.INSIDE
                snapshot["geofence_status"] = GeofenceOverallStatus.INSIDE.value
                snapshot["approaching_boundary"] = True
    elif prev_state == GeofenceOverallStatus.OUTSIDE.value and overall == GeofenceOverallStatus.INSIDE and per_zone_results:
        # Require moving meaningfully inside (radius - hyst_m) or 2 consecutive inside readings to clear OUTSIDE
        clearly_inside = any(
            dist <= max(0.0, float(z.radius_meters) - hyst_m)
            for z, dist, st in per_zone_results
            if st == GeofenceZoneStatus.INSIDE
        )
        if not clearly_inside:
            prev_res = await db.execute(
                select(Location)
                .where(Location.patient_id == patient_id, Location.id != location.id)
                .order_by(Location.timestamp.desc())
                .limit(1)
            )
            prev_loc = prev_res.scalar_one_or_none()
            prev_was_inside = False
            if prev_loc is not None and active_zones:
                p_lat, p_lon = float(prev_loc.latitude), float(prev_loc.longitude)
                prev_was_inside = any(
                    calculate_distance_meters(p_lat, p_lon, float(z.latitude), float(z.longitude)) <= float(z.radius_meters)
                    for z in active_zones
                )
            if not prev_was_inside:
                effective_overall = GeofenceOverallStatus.OUTSIDE
                snapshot["geofence_status"] = GeofenceOverallStatus.OUTSIDE.value

    if effective_overall == GeofenceOverallStatus.OUTSIDE:
        active_approaching = await alert_service.get_active_alert(
            db, patient_id, "APPROACHING_SAFE_ZONE_BOUNDARY"
        )
        if active_approaching is not None:
            active_approaching.status = AlertStatus.RESOLVED

        active_alert = await alert_service.get_active_alert(db, patient_id, "GEOFENCE_EXIT")
        is_transition_to_outside = prev_state != GeofenceOverallStatus.OUTSIDE.value

        if active_alert is None and is_transition_to_outside:
            # Determine if patient was previously inside (either via persisted state or previous location)
            was_inside = prev_state == GeofenceOverallStatus.INSIDE.value
            if not was_inside and prev_state is None:
                prev_result = await db.execute(
                    select(Location)
                    .where(Location.patient_id == patient_id, Location.id != location.id)
                    .order_by(Location.timestamp.desc())
                    .limit(1)
                )
                prev_loc = prev_result.scalar_one_or_none()
                if prev_loc is not None and active_zones:
                    p_lat, p_lon = float(prev_loc.latitude), float(prev_loc.longitude)
                    was_inside = any(
                        calculate_distance_meters(p_lat, p_lon, float(z.latitude), float(z.longitude)) <= float(z.radius_meters)
                        for z in active_zones
                    )

            if was_inside:
                alert = await alert_service.create_alert(
                    db,
                    patient_id=patient_id,
                    alert_type="GEOFENCE_EXIT",
                    severity=AlertSeverity.MEDIUM,
                    reason="Patient has moved outside their assigned safe area.",
                    latitude=lat_val,
                    longitude=lon_val,
                    occurred_at=occurred,
                    related_risk_event="event=GEOFENCE_EXIT;status=OUTSIDE",
                )
                await notification_service.notify_caregivers_of_alert(
                    db, alert, "ALERT: Patient has left the safe area!"
                )
                if patient is not None:
                    patient.geofence_outside_since = now
                    patient.geofence_reminder_count = 0
                    patient.geofence_last_reminder_at = now
                    patient.geofence_snoozed_until = None
        elif active_alert is not None:
            # Already outside: update existing alert & notification IN PLACE (no duplicate pop-ups)
            outside_since = (
                getattr(patient, "geofence_outside_since", None)
                or active_alert.occurred_at
                or now
            )
            outside_minutes = max(0, int((now - outside_since).total_seconds() // 60))
            active_alert.reason = (
                f"Patient has been outside their safe area for {outside_minutes} min."
                if outside_minutes >= 1
                else "Patient has moved outside their assigned safe area."
            )

            # Update existing UserNotification in place
            await db.execute(
                update(UserNotification)
                .where(
                    UserNotification.patient_id == patient_id,
                    UserNotification.event_type == "GEOFENCE_EXIT",
                )
                .values(body=active_alert.reason)
            )

            # Configurable reminders + single escalation to HIGH
            max_reminders = int(getattr(settings, "geofence_max_reminders", 3) or 3)
            interval_min = int(getattr(settings, "geofence_reminder_interval_minutes", 10) or 10)
            snoozed_until = getattr(patient, "geofence_snoozed_until", None) if patient else None
            is_snoozed = bool(snoozed_until and now < snoozed_until)

            if patient is not None and not is_snoozed:
                last_rem = patient.geofence_last_reminder_at or outside_since
                mins_since_rem = (now - last_rem).total_seconds() / 60.0
                if mins_since_rem >= interval_min:
                    if patient.geofence_reminder_count < max_reminders:
                        patient.geofence_reminder_count += 1
                        patient.geofence_last_reminder_at = now
                    elif active_alert.severity != AlertSeverity.HIGH:
                        active_alert.severity = AlertSeverity.HIGH
                        await db.execute(
                            update(UserNotification)
                            .where(
                                UserNotification.patient_id == patient_id,
                                UserNotification.event_type == "GEOFENCE_EXIT",
                            )
                            .values(
                                severity="HIGH",
                                title="URGENT: Patient Still Outside Safe Area",
                                body=active_alert.reason,
                            )
                        )
            elif outside_minutes >= settings.geofence_outside_escalation_minutes and active_alert.severity != AlertSeverity.HIGH:
                active_alert.severity = AlertSeverity.HIGH

        if patient is not None:
            patient.last_geofence_state = GeofenceOverallStatus.OUTSIDE.value
            if patient.geofence_outside_since is None:
                patient.geofence_outside_since = now
        await db.commit()

    elif effective_overall == GeofenceOverallStatus.INSIDE:
        active_exit = await alert_service.get_active_alert(db, patient_id, "GEOFENCE_EXIT")
        if active_exit is not None:
            active_exit.status = AlertStatus.RESOLVED
            zone_label = snapshot["primary_zone_name"] or "safe area"
            return_alert = await alert_service.create_alert(
                db,
                patient_id=patient_id,
                alert_type="RETURNED_TO_SAFE_ZONE",
                severity=AlertSeverity.LOW,
                reason=f"Patient returned safely inside {zone_label}.",
                latitude=lat_val,
                longitude=lon_val,
                occurred_at=occurred,
                related_risk_event="event=RETURNED_TO_SAFE_ZONE;status=INSIDE",
            )
            await notification_service.notify_caregivers_of_alert(
                db, return_alert, f"Update: Patient returned safely inside {zone_label}."
            )

        if patient is not None:
            patient.last_geofence_state = GeofenceOverallStatus.INSIDE.value
            patient.geofence_outside_since = None
            patient.geofence_reminder_count = 0
            patient.geofence_last_reminder_at = None
            patient.geofence_snoozed_until = None

        active_approaching = await alert_service.get_active_alert(
            db, patient_id, "APPROACHING_SAFE_ZONE_BOUNDARY"
        )
        if snapshot["approaching_boundary"]:
            if active_approaching is None:
                recent_cutoff = now - timedelta(minutes=10)
                recent_res = await db.execute(
                    select(Alert.id)
                    .where(
                        Alert.patient_id == patient_id,
                        Alert.alert_type == "APPROACHING_SAFE_ZONE_BOUNDARY",
                        Alert.occurred_at >= recent_cutoff,
                    )
                    .limit(1)
                )
                if recent_res.first() is None:
                    zone_label = snapshot["primary_zone_name"] or "safe zone"
                    edge_m = snapshot["distance_to_zone_edge_meters"]
                    edge_msg = f" (~{round(edge_m)}m from edge)" if edge_m is not None else ""
                    warn_alert = await alert_service.create_alert(
                        db,
                        patient_id=patient_id,
                        alert_type="APPROACHING_SAFE_ZONE_BOUNDARY",
                        severity=AlertSeverity.MEDIUM,
                        reason=f"Patient is approaching the boundary of {zone_label}{edge_msg}.",
                        latitude=lat_val,
                        longitude=lon_val,
                        occurred_at=occurred,
                        related_risk_event="event=APPROACHING_SAFE_ZONE_BOUNDARY;status=INSIDE",
                    )
                    await notification_service.notify_caregivers_of_alert(
                        db, warn_alert, f"Early warning: Patient is near edge of {zone_label}{edge_msg}."
                    )
        elif active_approaching is not None:
            deeply_inside = any(
                (dist / max(1.0, float(z.radius_meters))) < max(0.3, approaching_ratio - 0.05)
                for z, dist, st in per_zone_results
                if st == GeofenceZoneStatus.INSIDE
            )
            if deeply_inside:
                active_approaching.status = AlertStatus.RESOLVED
        await db.commit()
    else:
        if patient is not None:
            patient.last_geofence_state = effective_overall.value
            await db.commit()

    # Include persistent transition/reminder metadata in snapshot for UI
    if patient is not None:
        outside_since = patient.geofence_outside_since
        snapshot["outside_minutes"] = (
            max(0, int((now - outside_since).total_seconds() // 60))
            if outside_since and effective_overall == GeofenceOverallStatus.OUTSIDE
            else 0
        )
        snapshot["geofence_snoozed_until"] = (
            patient.geofence_snoozed_until.isoformat()
            if patient.geofence_snoozed_until and now < patient.geofence_snoozed_until
            else None
        )
        snapshot["geofence_reminder_count"] = int(patient.geofence_reminder_count or 0)

    return snapshot


async def evaluate_and_handle_geofence_transition(
    db: AsyncSession, patient_id: uuid.UUID, location: Location
) -> GeofenceOverallStatus:
    """Backwards-compatible wrapper returning GeofenceOverallStatus."""
    snapshot = await evaluate_and_handle_geofence_with_snapshot(db, patient_id, location)
    return GeofenceOverallStatus(snapshot["geofence_status"])
