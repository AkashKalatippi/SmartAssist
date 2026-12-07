from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import uuid

from app.api.deps import get_db, get_current_user, get_authorized_patient
from app.models.patient import Patient
from app.models.ml_result import MLResult
from app.schemas.ml import KMeansRequest, IsolationForestRequest, MLResultResponse, MLResultsPage
from app.services.ml_preprocessing import InsufficientDataError
from app.services.ml_service import evaluate_patient_kmeans, evaluate_patient_isolation_forest

router = APIRouter()


@router.post(
    "/{patient_id}/ml/kmeans",
    response_model=MLResultResponse,
    responses={422: {"description": "Insufficient data to run ML"}},
    dependencies=[Depends(get_current_user)],
)
async def evaluate_kmeans(
    patient_id: uuid.UUID,
    request: KMeansRequest,
    db: AsyncSession = Depends(get_db),
    patient: Patient = Depends(get_authorized_patient),
):
    try:
        return await evaluate_patient_kmeans(
            db,
            patient.id,
            n_clusters=request.n_clusters,
            time_window_days=request.time_window_days,
        )
    except InsufficientDataError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Insufficient data to run KMeans: {e}",
        )


@router.post(
    "/{patient_id}/ml/isolation-forest",
    response_model=MLResultResponse,
    responses={422: {"description": "Insufficient data to run ML"}},
    dependencies=[Depends(get_current_user)],
)
async def evaluate_isolation_forest(
    patient_id: uuid.UUID,
    request: IsolationForestRequest,
    db: AsyncSession = Depends(get_db),
    patient: Patient = Depends(get_authorized_patient),
):
    try:
        return await evaluate_patient_isolation_forest(
            db,
            patient.id,
            contamination=request.contamination,
            time_window_days=request.time_window_days,
        )
    except InsufficientDataError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Insufficient data to run Isolation Forest: {e}",
        )


@router.get(
    "/{patient_id}/ml/results",
    response_model=MLResultsPage,
    dependencies=[Depends(get_current_user)],
)
async def get_ml_results(
    patient_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    patient: Patient = Depends(get_authorized_patient),
):
    stmt = (
        select(MLResult)
        .where(MLResult.patient_id == patient.id)
        .order_by(MLResult.processed_at.desc())
        .offset(offset)
        .limit(limit + 1)
    )
    result = await db.execute(stmt)
    rows = list(result.scalars().all())

    has_more = len(rows) > limit
    if has_more:
        rows = rows[:-1]

    return MLResultsPage(
        items=rows,
        limit=limit,
        offset=offset,
        has_more=has_more,
    )
