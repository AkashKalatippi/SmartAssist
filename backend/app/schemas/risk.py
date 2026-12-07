import enum
import uuid
from datetime import datetime

from pydantic import BaseModel

from app.schemas.alert import AlertResponse
from app.schemas.geofence import GeofenceOverallStatus
from app.schemas.tracking import TrackingStatus


class MLStatus(str, enum.Enum):
    """Whether enough location history existed to actually run the ML
    models this time — never a fabricated result when it didn't."""

    OK = "OK"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class RiskLevel(str, enum.Enum):
    """
    Technical risk levels only — see docs/ml-risk-detection.md. These
    describe how many independent technical signals (geofence,
    anomaly detection, staleness, cluster distance) are currently
    active, nothing more. Never a medical diagnosis or a claim about
    the patient's actual physical safety.
    """

    NORMAL = "NORMAL"
    WARNING = "WARNING"
    HIGH = "HIGH"


class RiskFactor(str, enum.Enum):
    """Each is independently true/false and independently documented
    and configurable (weight) in app/core/config.py."""

    OUTSIDE_SAFE_ZONE = "OUTSIDE_SAFE_ZONE"
    ANOMALOUS_MOVEMENT = "ANOMALOUS_MOVEMENT"
    STALE_LOCATION = "STALE_LOCATION"
    FAR_FROM_KNOWN_PATTERN = "FAR_FROM_KNOWN_PATTERN"


class KMeansInfo(BaseModel):
    cluster_id: int
    cluster_count: int
    distance_to_centroid_meters: float
    far_from_known_pattern: bool


class IsolationForestInfo(BaseModel):
    is_anomaly: bool
    anomaly_score: float


class ClusterSummary(BaseModel):
    cluster_id: int
    label: str
    centroid_lat: float
    centroid_lon: float
    dwell_share: float
    visit_count: int
    radius_p90_m: float
    radius_p95_m: float
    typical_hours: list[int]
    is_home_like: bool = False


class MovementAnalysis(BaseModel):
    tortuosity: float = 1.0
    radius_of_gyration_m: float = 0.0
    direction_changes_deg: float = 0.0
    speed_kmh: float = 0.0


class DataQualitySummary(BaseModel):
    input_count: int = 0
    usable_count: int = 0
    time_span_minutes: float = 0.0
    dropped_teleport: int = 0
    dropped_duplicate_timestamp: int = 0
    dropped_duplicate_coords: int = 0
    dropped_poor_accuracy: int = 0
    dropped_stationary_drift: int = 0


class RiskAssessmentResponse(BaseModel):
    """
    One combined ML + geofence + freshness + risk-scoring response —
    deliberately not split across separate K-Means/Isolation-Forest/
    risk endpoints, for the same reason Phase 7 combined latest
    location + tracking status: the caregiver dashboard always needs
    all of this together, and splitting it would mean extra round
    trips and re-running the same underlying queries/models more than
    once. See docs/risk-model.md.
    """

    patient_id: uuid.UUID
    ml_status: MLStatus
    ml_locations_used: int
    ml_min_locations_required: int
    kmeans: KMeansInfo | None
    isolation_forest: IsolationForestInfo | None
    geofence_status: GeofenceOverallStatus
    tracking_status: TrackingStatus
    risk_level: RiskLevel
    risk_score: int
    # Normalised 0–1 confidence in this assessment.  When ml_status is
    # INSUFFICIENT_DATA, confidence is low regardless of other signals.
    confidence: float
    risk_factors: list[RiskFactor]
    # Alerts created BY THIS evaluation call only — usually empty,
    # because of alert de-duplication (see app/services/alert_service.py).
    # The full alert history is retrieved separately via
    # GET /api/patients/{patient_id}/alerts.
    new_alerts: list[AlertResponse]
    evaluated_at: datetime
    # Enriched fields for T10 Risk / ML Panel
    clusters: list[ClusterSummary] = []
    movement_analysis: MovementAnalysis | None = None
    transport_mode: str | None = None
    data_quality: DataQualitySummary | None = None
    factor_details: list[str] = []
    time_span_minutes: float = 0.0
