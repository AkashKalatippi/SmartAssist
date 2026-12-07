"""
Risk Detection Engine: combines K-Means, Isolation Forest, geofence
status, and location freshness into one deterministic, configurable
risk level (NORMAL / WARNING / HIGH), persists ML results for the
patient's current location, and creates de-duplicated alerts (plus
their notifications) when warranted.

This is a purely technical, rule-based synthesis of existing signals.
K-Means and Isolation Forest never individually decide anything —
each contributes at most one weighted point to a documented,
configurable score (app/core/config.py). None of this is a medical
diagnosis. See docs/risk-model.md for the full design.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.alert import Alert, AlertSeverity
from app.models.location import Location
from app.models.ml_result import MLAlgorithm, MLResult
from app.schemas.alert import AlertResponse
from app.schemas.geofence import GeofenceOverallStatus
from app.schemas.risk import (
    ClusterSummary,
    DataQualitySummary,
    IsolationForestInfo,
    KMeansInfo,
    MLStatus,
    MovementAnalysis,
    RiskAssessmentResponse,
    RiskFactor,
    RiskLevel,
)
from app.schemas.tracking import TrackingStatus
from app.services import alert_service, notification_service
from app.services.kmeans_service import run_kmeans, run_kmeans_v2
from app.services.isolation_forest_service import run_isolation_forest
from app.services.geofence_service import evaluate_geofence
from app.services.ml_preprocessing import InsufficientDataError, prepare_features, prepare_features_v2
from app.services.tracking_service import get_tracking_status

ALERT_TYPE_GEOFENCE_EXIT = "GEOFENCE_EXIT"
ALERT_TYPE_ANOMALOUS_MOVEMENT = "ANOMALOUS_MOVEMENT"
ALERT_TYPE_HIGH_RISK = "HIGH_RISK"


def classify_transport_mode(speed_kmh: float) -> str:
    """Classifies movement mode by speed band."""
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


def _compute_confidence(
    ml_status: MLStatus,
    ml_locations_used: int,
    ml_min_required: int,
    risk_factors: list[RiskFactor],
) -> float:
    """
    Returns a 0–1 confidence score for this risk assessment.

    Rules (cumulative, not medical):
      - INSUFFICIENT_DATA: base 0.30 (geofence/freshness signals still valid)
      - ML OK with exactly min_required locations: base 0.55
      - ML OK with >= 3× min_required locations: base 0.85
      - ML OK, between min and 3×: interpolate linearly
      - +0.05 if geofence signal present (OUTSIDE_SAFE_ZONE)
      - Capped at 1.0

    This is a technical confidence in the completeness of input data,
    NOT a medical certainty or safety guarantee.
    """
    if ml_status == MLStatus.INSUFFICIENT_DATA:
        base = 0.30
    else:
        ratio = ml_locations_used / max(ml_min_required, 1)
        # Interpolate: ratio=1.0 → 0.55, ratio=3.0 → 0.85
        base = min(0.55 + (ratio - 1.0) / 2.0 * 0.30, 0.85)

    bonus = 0.05 if RiskFactor.OUTSIDE_SAFE_ZONE in risk_factors else 0.0
    return round(min(base + bonus, 1.0), 3)


async def _get_recent_locations(db: AsyncSession, patient_id: uuid.UUID) -> list[Location]:
    """
    Bounded on both ends: only within ML_HISTORY_WINDOW_DAYS, and
    never more than ML_MAX_TRAINING_SAMPLES rows — when a patient has
    more than that within the window, the MOST RECENT ones are kept
    (fetched newest-first, then reversed back to ascending order).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.ml_history_window_days)
    stmt = (
        select(Location)
        .where(Location.patient_id == patient_id, Location.timestamp >= cutoff)
        .order_by(Location.timestamp.desc())
        .limit(settings.ml_max_training_samples)
    )
    result = await db.execute(stmt)
    rows = list(result.scalars().all())
    rows.reverse()
    return rows


async def _ml_result_exists(db: AsyncSession, location_id: uuid.UUID, algorithm: MLAlgorithm) -> bool:
    result = await db.execute(
        select(MLResult.id)
        .where(MLResult.location_id == location_id, MLResult.algorithm == algorithm)
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def _persist_ml_result_if_new(
    db: AsyncSession,
    patient_id: uuid.UUID,
    location_id: uuid.UUID,
    algorithm: MLAlgorithm,
    *,
    cluster_id: int | None = None,
    is_anomaly: bool | None = None,
    anomaly_score: float | None = None,
    distance_value: float | None = None,
) -> None:
    """
    Idempotent per (location_id, algorithm): re-evaluating risk for a
    patient whose newest location hasn't changed since the last
    evaluation (e.g. back-to-back poll ticks) never inserts a
    duplicate ml_results row for it. Only the CURRENT location's
    result is ever persisted here — the rest of the training window
    exists only in memory, to fit the models.
    """
    if await _ml_result_exists(db, location_id, algorithm):
        return
    db.add(
        MLResult(
            patient_id=patient_id,
            location_id=location_id,
            algorithm=algorithm,
            cluster_id=cluster_id,
            is_anomaly=is_anomaly,
            anomaly_score=anomaly_score,
            distance_value=distance_value,
            model_version="v1",
            processed_at=datetime.now(timezone.utc),
        )
    )


async def _generate_alerts_if_warranted(
    db: AsyncSession,
    patient_id: uuid.UUID,
    latest_location: Location | None,
    risk_level: RiskLevel,
    risk_score: int,
    risk_factors: list[RiskFactor],
    now: datetime,
) -> list[Alert]:
    """
    Each candidate alert type is independently gated by its own risk
    factor (or, for HIGH_RISK, the composite level) and independently
    de-duplicated (app/services/alert_service.get_active_alert) — a
    patient can have at most one ACTIVE/ACKNOWLEDGED alert of each
    type at a time.
    """
    candidates: list[tuple[str, AlertSeverity, str]] = []
    escalated = AlertSeverity.HIGH if risk_level == RiskLevel.HIGH else AlertSeverity.MEDIUM

    if RiskFactor.OUTSIDE_SAFE_ZONE in risk_factors:
        candidates.append((
            ALERT_TYPE_GEOFENCE_EXIT,
            escalated,
            "Patient's latest location is outside every active safe zone.",
        ))
    if RiskFactor.ANOMALOUS_MOVEMENT in risk_factors:
        candidates.append((
            ALERT_TYPE_ANOMALOUS_MOVEMENT,
            escalated,
            "Recent movement was flagged as statistically unusual compared with this patient's own history.",
        ))
    if risk_level == RiskLevel.HIGH:
        candidates.append((
            ALERT_TYPE_HIGH_RISK,
            AlertSeverity.HIGH,
            "Combined risk signals reached the HIGH threshold.",
        ))

    related_risk_event = (
        f"risk_score={risk_score};factors={','.join(factor.value for factor in risk_factors)}"
    )
    occurred_at = latest_location.timestamp if latest_location is not None else now
    latitude = float(latest_location.latitude) if latest_location is not None else None
    longitude = float(latest_location.longitude) if latest_location is not None else None

    created: list[Alert] = []
    for alert_type, severity, reason in candidates:
        if await alert_service.get_active_alert(db, patient_id, alert_type) is not None:
            continue
        alert = await alert_service.create_alert(
            db,
            patient_id=patient_id,
            alert_type=alert_type,
            severity=severity,
            reason=reason,
            latitude=latitude,
            longitude=longitude,
            occurred_at=occurred_at,
            related_risk_event=related_risk_event,
        )
        await notification_service.notify_caregivers_of_alert(
            db, alert, message=f"{alert_type}: {reason}"
        )
        created.append(alert)

    return created


async def _within_cooldown(db: AsyncSession, patient_id: uuid.UUID, now: datetime) -> bool:
    """
    Returns True if a HIGH_RISK alert for this patient was created
    within the last RISK_COOLDOWN_MINUTES. Used to apply hysteresis —
    avoid re-running the full ML pipeline and re-alerting on every
    polling tick when the patient is already in a high-risk state.
    """
    cooldown_cutoff = now - timedelta(minutes=settings.risk_cooldown_minutes)
    result = await db.execute(
        select(Alert.id)
        .where(
            Alert.patient_id == patient_id,
            Alert.alert_type == ALERT_TYPE_HIGH_RISK,
            Alert.created_at >= cooldown_cutoff,
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def compute_risk(db: AsyncSession, patient_id: uuid.UUID) -> RiskAssessmentResponse:
    now = datetime.now(timezone.utc)

    latest_location, tracking_status, _last_seen_at, _age = await get_tracking_status(db, patient_id)
    geofence_status, _geo_location, _zone_results = await evaluate_geofence(db, patient_id)

    kmeans_info: KMeansInfo | None = None
    isolation_forest_info: IsolationForestInfo | None = None
    ml_status = MLStatus.INSUFFICIENT_DATA
    ml_locations_used = 0

    clusters: list[ClusterSummary] = []
    movement_analysis: MovementAnalysis | None = None
    data_quality: DataQualitySummary | None = None
    factor_details: list[str] = []
    time_span_minutes = 0.0

    speed_mps = float(latest_location.speed) if latest_location and latest_location.speed is not None else 0.0
    speed_kmh = round(speed_mps * 3.6, 1)
    transport_mode = classify_transport_mode(speed_kmh)

    if latest_location is not None:
        recent_locations = await _get_recent_locations(db, patient_id)
        if len(recent_locations) >= 2:
            time_span_minutes = round((recent_locations[-1].timestamp - recent_locations[0].timestamp).total_seconds() / 60.0, 1)

        try:
            prepared = prepare_features_v2(recent_locations, settings.ml_min_locations_required)
        except InsufficientDataError:
            prepared = None

        if prepared is not None:
            ml_status = MLStatus.OK
            ml_locations_used = len(prepared.locations)

            # Run K-Means clustering and Isolation Forest anomaly detection
            kmeans_v2_result = run_kmeans_v2(prepared)
            iso_result = run_isolation_forest(
                prepared.features,
                settings.ml_isolation_forest_contamination,
                settings.ml_isolation_forest_random_state,
            )

            clusters = [
                ClusterSummary(
                    cluster_id=c.cluster_id,
                    label=c.label,
                    centroid_lat=round(c.centroid_lat, 6),
                    centroid_lon=round(c.centroid_lon, 6),
                    dwell_share=round(c.dwell_share, 3),
                    visit_count=c.size,
                    radius_p90_m=round(c.radius_p90_m, 1),
                    radius_p95_m=round(c.radius_p95_m, 1),
                    typical_hours=c.typical_hours,
                    is_home_like=c.is_home_like,
                )
                for c in kmeans_v2_result.clusters
            ]

            latest_index = len(prepared.locations) - 1
            latest_point_location = prepared.locations[latest_index]
            latest_kmeans_point = kmeans_v2_result.per_point[latest_index] if kmeans_v2_result.per_point else None
            latest_iso_point = iso_result.per_point[latest_index] if iso_result.per_point else None

            dist_to_centroid = latest_kmeans_point.distance_to_centroid_meters if latest_kmeans_point else 0.0
            far_from_pattern = latest_kmeans_point.far_from_known_pattern if latest_kmeans_point else False

            kmeans_info = KMeansInfo(
                cluster_id=latest_kmeans_point.cluster_id if latest_kmeans_point else 0,
                cluster_count=kmeans_v2_result.cluster_count,
                distance_to_centroid_meters=dist_to_centroid,
                far_from_known_pattern=far_from_pattern,
            )
            isolation_forest_info = IsolationForestInfo(
                is_anomaly=latest_iso_point.is_anomaly if latest_iso_point else False,
                anomaly_score=latest_iso_point.anomaly_score if latest_iso_point else 0.0,
            )

            # Movement analysis from prepared raw features
            tortuosity = 1.0
            gyration_m = 0.0
            turn_angle_deg = 0.0
            if "tortuosity" in prepared.raw_features.columns:
                tortuosity = round(float(prepared.raw_features["tortuosity"].iloc[-1]), 2)
            if "radius_gyration_m" in prepared.raw_features.columns:
                gyration_m = round(float(prepared.raw_features["radius_gyration_m"].iloc[-1]), 1)
            if "turn_angle_deg" in prepared.raw_features.columns:
                turn_angle_deg = round(float(prepared.raw_features["turn_angle_deg"].iloc[-1]), 1)

            movement_analysis = MovementAnalysis(
                tortuosity=tortuosity,
                radius_of_gyration_m=gyration_m,
                direction_changes_deg=turn_angle_deg,
                speed_kmh=speed_kmh,
            )

            dq = prepared.data_quality
            data_quality = DataQualitySummary(
                input_count=dq.input_count,
                usable_count=dq.usable_count,
                time_span_minutes=time_span_minutes,
                dropped_teleport=dq.dropped_teleport,
                dropped_duplicate_timestamp=dq.dropped_duplicate_timestamp,
                dropped_duplicate_coords=dq.dropped_duplicate_coords,
                dropped_poor_accuracy=dq.dropped_poor_accuracy,
                dropped_stationary_drift=dq.dropped_stationary_drift,
            )

            await _persist_ml_result_if_new(
                db, patient_id, latest_point_location.id, MLAlgorithm.KMEANS,
                cluster_id=latest_kmeans_point.cluster_id if latest_kmeans_point else 0,
                distance_value=dist_to_centroid,
            )
            await _persist_ml_result_if_new(
                db, patient_id, latest_point_location.id, MLAlgorithm.ISOLATION_FOREST,
                is_anomaly=latest_iso_point.is_anomaly if latest_iso_point else False,
                anomaly_score=latest_iso_point.anomaly_score if latest_iso_point else 0.0,
            )
        else:
            data_quality = DataQualitySummary(
                input_count=len(recent_locations),
                usable_count=len(recent_locations),
                time_span_minutes=time_span_minutes,
            )
            movement_analysis = MovementAnalysis(speed_kmh=speed_kmh)

    risk_factors: list[RiskFactor] = []
    risk_score = 0

    if geofence_status == GeofenceOverallStatus.OUTSIDE:
        risk_factors.append(RiskFactor.OUTSIDE_SAFE_ZONE)
        risk_score += settings.risk_weight_outside_safe_zone

    if isolation_forest_info is not None and isolation_forest_info.is_anomaly:
        risk_factors.append(RiskFactor.ANOMALOUS_MOVEMENT)
        risk_score += settings.risk_weight_anomalous_movement

    if tracking_status == TrackingStatus.STALE:
        risk_factors.append(RiskFactor.STALE_LOCATION)
        risk_score += settings.risk_weight_stale_location

    if kmeans_info is not None and kmeans_info.far_from_known_pattern:
        risk_factors.append(RiskFactor.FAR_FROM_KNOWN_PATTERN)
        risk_score += settings.risk_weight_far_from_cluster

    if risk_score >= settings.risk_threshold_high:
        risk_level = RiskLevel.HIGH
    elif risk_score >= settings.risk_threshold_warning:
        risk_level = RiskLevel.WARNING
    else:
        risk_level = RiskLevel.NORMAL

    # Hysteresis: hold HIGH risk level during cooldown period to prevent flapping
    if risk_level != RiskLevel.HIGH and await _within_cooldown(db, patient_id, now):
        risk_level = RiskLevel.HIGH

    confidence = _compute_confidence(ml_status, ml_locations_used, settings.ml_min_locations_required, risk_factors)

    # Build factor details with plain language units
    if speed_kmh > 0.5:
        factor_details.append(f"Speed {speed_kmh} km/h ({transport_mode.replace('_', ' ').lower()})")
    else:
        factor_details.append("Stationary (speed < 0.5 km/h)")

    if kmeans_info is not None:
        dist_m = int(round(kmeans_info.distance_to_centroid_meters))
        if kmeans_info.far_from_known_pattern:
            factor_details.append(f"{dist_m} m from usual places (far from routine)")
        elif clusters and kmeans_info.cluster_id < len(clusters):
            factor_details.append(f"{dist_m} m from {clusters[kmeans_info.cluster_id].label}")

    if geofence_status == GeofenceOverallStatus.OUTSIDE:
        factor_details.append("Outside safe zone")

    if latest_location is not None:
        loc_dt = latest_location.timestamp
        time_str = loc_dt.strftime("%H:%M")
        if loc_dt.hour >= 22 or loc_dt.hour < 6:
            factor_details.append(f"Night hours ({time_str} UTC)")
        else:
            factor_details.append(f"Daytime ({time_str} UTC)")

    if isolation_forest_info is not None and isolation_forest_info.is_anomaly:
        factor_details.append("Anomalous movement pattern detected")

    if tracking_status == TrackingStatus.STALE:
        factor_details.append("Location signal stale (> 15 min)")

    new_alerts = await _generate_alerts_if_warranted(
        db, patient_id, latest_location, risk_level, risk_score, risk_factors, now
    )

    await db.commit()

    return RiskAssessmentResponse(
        patient_id=patient_id,
        ml_status=ml_status,
        ml_locations_used=ml_locations_used,
        ml_min_locations_required=settings.ml_min_locations_required,
        kmeans=kmeans_info,
        isolation_forest=isolation_forest_info,
        geofence_status=geofence_status,
        tracking_status=tracking_status,
        risk_level=risk_level,
        risk_score=risk_score,
        confidence=confidence,
        risk_factors=risk_factors,
        new_alerts=[AlertResponse.model_validate(alert) for alert in new_alerts],
        evaluated_at=now,
        clusters=clusters,
        movement_analysis=movement_analysis,
        transport_mode=transport_mode,
        data_quality=data_quality,
        factor_details=factor_details,
        time_span_minutes=time_span_minutes,
    )


async def get_latest_risk(db: AsyncSession, patient_id: uuid.UUID) -> RiskAssessmentResponse:
    """
    Read-only: reconstructs the last risk assessment from persisted
    ML results + live geofence/tracking status. Does NOT run the ML
    models, does NOT write any rows, does NOT create alerts.
    """
    now = datetime.now(timezone.utc)
    latest_location, tracking_status, _last_seen_at, _age = await get_tracking_status(db, patient_id)
    geofence_status, _geo_location, _zone_results = await evaluate_geofence(db, patient_id)

    kmeans_info: KMeansInfo | None = None
    isolation_forest_info: IsolationForestInfo | None = None
    ml_status = MLStatus.INSUFFICIENT_DATA
    ml_locations_used = 0

    if latest_location is not None:
        result_kmeans = await db.execute(
            select(MLResult)
            .where(MLResult.location_id == latest_location.id, MLResult.algorithm == MLAlgorithm.KMEANS)
            .limit(1)
        )
        km_res = result_kmeans.scalar_one_or_none()

        result_iso = await db.execute(
            select(MLResult)
            .where(MLResult.location_id == latest_location.id, MLResult.algorithm == MLAlgorithm.ISOLATION_FOREST)
            .limit(1)
        )
        iso_res = result_iso.scalar_one_or_none()

        if km_res or iso_res:
            ml_status = MLStatus.OK

        if km_res:
            kmeans_info = KMeansInfo(
                cluster_id=km_res.cluster_id or 0,
                cluster_count=0,
                distance_to_centroid_meters=km_res.distance_value or 0.0,
                far_from_known_pattern=(km_res.distance_value or 0.0) > settings.ml_far_from_cluster_meters,
            )

        if iso_res:
            isolation_forest_info = IsolationForestInfo(
                is_anomaly=iso_res.is_anomaly or False,
                anomaly_score=iso_res.anomaly_score or 0.0,
            )

    risk_factors: list[RiskFactor] = []
    risk_score = 0

    if geofence_status == GeofenceOverallStatus.OUTSIDE:
        risk_factors.append(RiskFactor.OUTSIDE_SAFE_ZONE)
        risk_score += settings.risk_weight_outside_safe_zone

    if isolation_forest_info is not None and isolation_forest_info.is_anomaly:
        risk_factors.append(RiskFactor.ANOMALOUS_MOVEMENT)
        risk_score += settings.risk_weight_anomalous_movement

    if tracking_status == TrackingStatus.STALE:
        risk_factors.append(RiskFactor.STALE_LOCATION)
        risk_score += settings.risk_weight_stale_location

    if kmeans_info is not None and kmeans_info.far_from_known_pattern:
        risk_factors.append(RiskFactor.FAR_FROM_KNOWN_PATTERN)
        risk_score += settings.risk_weight_far_from_cluster

    if risk_score >= settings.risk_threshold_high:
        risk_level = RiskLevel.HIGH
    elif risk_score >= settings.risk_threshold_warning:
        risk_level = RiskLevel.WARNING
    else:
        risk_level = RiskLevel.NORMAL

    confidence = _compute_confidence(ml_status, ml_locations_used, settings.ml_min_locations_required, risk_factors)

    speed_mps = float(latest_location.speed) if latest_location and latest_location.speed is not None else 0.0
    speed_kmh = round(speed_mps * 3.6, 1)
    transport_mode = classify_transport_mode(speed_kmh)

    factor_details: list[str] = []
    if speed_kmh > 0.5:
        factor_details.append(f"Speed {speed_kmh} km/h ({transport_mode.replace('_', ' ').lower()})")
    else:
        factor_details.append("Stationary (speed < 0.5 km/h)")

    if kmeans_info is not None:
        dist_m = int(round(kmeans_info.distance_to_centroid_meters))
        if kmeans_info.far_from_known_pattern:
            factor_details.append(f"{dist_m} m from usual places (far from routine)")
        else:
            factor_details.append(f"{dist_m} m from usual place #{kmeans_info.cluster_id + 1}")

    if geofence_status == GeofenceOverallStatus.OUTSIDE:
        factor_details.append("Outside safe zone")

    if latest_location is not None:
        loc_dt = latest_location.timestamp
        time_str = loc_dt.strftime("%H:%M")
        if loc_dt.hour >= 22 or loc_dt.hour < 6:
            factor_details.append(f"Night hours ({time_str} UTC)")
        else:
            factor_details.append(f"Daytime ({time_str} UTC)")

    if isolation_forest_info is not None and isolation_forest_info.is_anomaly:
        factor_details.append("Anomalous movement pattern detected")

    if tracking_status == TrackingStatus.STALE:
        factor_details.append("Location signal stale (> 15 min)")

    return RiskAssessmentResponse(
        patient_id=patient_id,
        ml_status=ml_status,
        ml_locations_used=ml_locations_used,
        ml_min_locations_required=settings.ml_min_locations_required,
        kmeans=kmeans_info,
        isolation_forest=isolation_forest_info,
        geofence_status=geofence_status,
        tracking_status=tracking_status,
        risk_level=risk_level,
        risk_score=risk_score,
        confidence=confidence,
        risk_factors=risk_factors,
        new_alerts=[],
        evaluated_at=now,
        clusters=[],
        movement_analysis=MovementAnalysis(speed_kmh=speed_kmh),
        transport_mode=transport_mode,
        data_quality=DataQualitySummary(input_count=ml_locations_used, usable_count=ml_locations_used),
        factor_details=factor_details,
        time_span_minutes=0.0,
    )

