from datetime import datetime
import uuid
from pydantic import BaseModel, ConfigDict, Field

class KMeansRequest(BaseModel):
    n_clusters: int = Field(3, ge=2, le=10, description="Number of clusters to form")
    time_window_days: int = Field(7, ge=1, le=30, description="Optional time window in days")

class IsolationForestRequest(BaseModel):
    contamination: float = Field(0.05, gt=0.0, le=0.5, description="Contamination factor for anomalies")
    time_window_days: int = Field(7, ge=1, le=30, description="Optional time window in days")

class MLResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    location_id: uuid.UUID
    algorithm: str
    cluster_id: int | None = None
    is_anomaly: bool | None = None
    anomaly_score: float | None = None
    distance_value: float | None = None
    model_version: str
    processed_at: datetime

class MLResultsPage(BaseModel):
    items: list[MLResultResponse]
    limit: int
    offset: int
    has_more: bool
