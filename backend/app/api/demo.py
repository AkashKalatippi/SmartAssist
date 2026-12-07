"""
Demo mode endpoints: seeded patients, GPS simulator, and demo cleanup.
Gated: strictly returns 403 Forbidden if ENVIRONMENT != 'development'.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from scripts import seed_demo

router = APIRouter(prefix="/api/demo", tags=["demo-data"])


def _require_development_environment():
    if settings.environment.lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo data operations are strictly prohibited outside development mode.",
        )


class DemoSeedResponse(BaseModel):
    status: str
    message: str
    patients: list[dict]


class DemoRemoveResponse(BaseModel):
    status: str
    message: str
    removed_count: int


@router.post("/seed", response_model=DemoSeedResponse)
async def seed_demo_data(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DemoSeedResponse:
    _require_development_environment()

    patients = await seed_demo.seed_demo_patients(db, current_user.id)
    return DemoSeedResponse(
        status="success",
        message="5 demo patients seeded successfully.",
        patients=patients,
    )


@router.post("/simulate-gps")
async def simulate_gps(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_development_environment()

    updated = await seed_demo.simulate_gps_tick(db, current_user.id)
    return {"status": "success", "simulated_patients": updated}


@router.delete("/remove", response_model=DemoRemoveResponse)
async def remove_demo_data(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DemoRemoveResponse:
    _require_development_environment()

    removed = await seed_demo.remove_all_demo_data(db, current_user.id)
    return DemoRemoveResponse(
        status="success",
        message=f"Removed {removed} demo patients and associated records.",
        removed_count=removed,
    )
