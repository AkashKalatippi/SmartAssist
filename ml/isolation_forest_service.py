"""
Canonical Isolation Forest Anomaly Detection Service for SmartAssist.
Detects wandering and movement anomalies on sliding window feature vectors with k-of-n smoothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.services.isolation_forest_service import (
    FEATURE_EXPLANATIONS,
    FEATURE_FRIENDLY_NAMES,
    IFPointResult,
    IFResultV2,
    fit_and_score,
    predict_point,
)

__all__ = [
    "FEATURE_EXPLANATIONS",
    "FEATURE_FRIENDLY_NAMES",
    "IFPointResult",
    "IFResultV2",
    "fit_and_score",
    "predict_point",
]

