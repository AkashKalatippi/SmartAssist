"""
ML Service: Orchestrates K-Means clustering and Isolation Forest anomaly
evaluation and persistence for patient tracking data.
"""

from datetime import datetime, timedelta, timezone
import uuid
import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.location import Location
from app.models.ml_result import MLAlgorithm, MLResult
from app.services.kmeans_service import run_kmeans_v2
from app.services.isolation_forest_service import run_isolation_forest_v2
from app.services.ml_preprocessing import prepare_features, prepare_features_v2, InsufficientDataError


async def get_locations_for_ml(
    db: AsyncSession, patient_id: uuid.UUID, time_window_days: int
) -> list[Location]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=time_window_days)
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


async def save_ml_result(
    db: AsyncSession,
    patient_id: uuid.UUID,
    location_id: uuid.UUID,
    algorithm: MLAlgorithm,
    cluster_id: int | None = None,
    is_anomaly: bool | None = None,
    anomaly_score: float | None = None,
    distance_value: float | None = None,
    model_version: str = "v2.0",
) -> MLResult:
    result = MLResult(
        patient_id=patient_id,
        location_id=location_id,
        algorithm=algorithm,
        cluster_id=cluster_id,
        is_anomaly=is_anomaly,
        anomaly_score=anomaly_score,
        distance_value=distance_value,
        model_version=model_version,
        processed_at=datetime.now(timezone.utc),
    )
    db.add(result)
    await db.flush()
    return result


async def evaluate_patient_kmeans(
    db: AsyncSession,
    patient_id: uuid.UUID,
    n_clusters: int = 3,
    time_window_days: int = 7,
) -> MLResult:
    locations = await get_locations_for_ml(db, patient_id, time_window_days)
    if len(locations) < settings.ml_min_locations_required:
        raise InsufficientDataError(len(locations), settings.ml_min_locations_required)

    try:
        prepared = prepare_features_v2(locations, min_required=settings.ml_min_locations_required)
    except InsufficientDataError:
        prepared = prepare_features(locations, min_required=settings.ml_min_locations_required)

    kmeans_result = run_kmeans_v2(prepared, n_clusters=n_clusters, random_state=settings.ml_kmeans_random_state)

    latest_index = len(prepared.locations) - 1
    latest_location = prepared.locations[latest_index]
    latest_kmeans_point = kmeans_result.per_point[latest_index]

    ml_result = await save_ml_result(
        db,
        patient_id,
        latest_location.id,
        MLAlgorithm.KMEANS,
        cluster_id=latest_kmeans_point.cluster_id,
        distance_value=latest_kmeans_point.distance_to_centroid_meters,
        model_version="v2.0",
    )
    await db.commit()
    await db.refresh(ml_result)
    return ml_result


async def evaluate_patient_isolation_forest(
    db: AsyncSession,
    patient_id: uuid.UUID,
    contamination: float = 0.05,
    time_window_days: int = 7,
) -> MLResult:
    locations = await get_locations_for_ml(db, patient_id, time_window_days)
    if len(locations) < settings.ml_min_locations_required:
        raise InsufficientDataError(len(locations), settings.ml_min_locations_required)

    try:
        prepared = prepare_features_v2(locations, min_required=settings.ml_min_locations_required)
    except InsufficientDataError:
        prepared = prepare_features(locations, min_required=settings.ml_min_locations_required)

    baseline_features = prepared.features.iloc[:-1]
    recent_features = prepared.features.iloc[-1:]

    iso_result = run_isolation_forest_v2(
        baseline_features,
        recent_features,
        contamination=contamination,
        random_state=settings.ml_isolation_forest_random_state,
    )

    latest_index = len(prepared.locations) - 1
    latest_location = prepared.locations[latest_index]
    latest_iso_point = iso_result.per_point[-1]

    ml_result = await save_ml_result(
        db,
        patient_id,
        latest_location.id,
        MLAlgorithm.ISOLATION_FOREST,
        is_anomaly=latest_iso_point.is_anomaly,
        anomaly_score=latest_iso_point.anomaly_score_normalized,
        model_version="v2.0",
    )
    await db.commit()
    await db.refresh(ml_result)
    return ml_result

