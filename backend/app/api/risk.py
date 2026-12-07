"""
Caregiver-protected risk assessment: combines K-Means, Isolation
Forest, geofence status, and location freshness into one risk level.

GET  /api/patients/{id}/risk         — read-only: latest persisted result
POST /api/patients/{id}/risk/evaluate — runs the full ML pipeline,
    persists results, and creates de-duplicated alerts as a side effect.

See docs/risk-model.md.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient
from app.db.session import get_db
from app.models.patient import Patient
from app.schemas.risk import RiskAssessmentResponse
from app.services import risk_detection_service

router = APIRouter(prefix="/api/patients/{patient_id}", tags=["risk-detection"])


@router.get("/risk", response_model=RiskAssessmentResponse)
async def get_risk_assessment(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> RiskAssessmentResponse:
    """
    Caregiver-protected risk assessment: combines K-Means, Isolation
    Forest, geofence status, and location freshness into one risk level,
    persisting ML results and creating any warranted (de-duplicated)
    alerts + notifications as a side effect.
    """
    return await risk_detection_service.compute_risk(db, patient.id)


@router.post("/risk/evaluate", response_model=RiskAssessmentResponse)
async def evaluate_risk(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> RiskAssessmentResponse:
    """
    Runs the full ML pipeline (K-Means + Isolation Forest), persists
    results for the latest location, and creates de-duplicated alerts
    as a side effect. Applies hysteresis: if a HIGH_RISK alert was
    created within RISK_COOLDOWN_MINUTES, alert generation is skipped.
    """
    return await risk_detection_service.compute_risk(db, patient.id)

