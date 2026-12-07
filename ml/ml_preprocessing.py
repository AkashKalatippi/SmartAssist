"""
Canonical ML Preprocessing pipeline for SmartAssist.
Provides metric projection, feature engineering, and data quality checks.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure backend is in python path
_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.services.ml_preprocessing import (
    ALL_FEATURE_COLUMNS,
    FEATURE_COLUMNS,
    FEATURE_VERSION,
    ML_MAX_ACCURACY_METERS,
    ML_MAX_SPEED_MPS,
    DataQuality,
    InsufficientDataError,
    PreparedLocationsV2,
    _haversine_m,
    _latlon_to_local_en,
    prepare_features,
    prepare_features_v2,
    prepare_locations,
)

__all__ = [
    "ALL_FEATURE_COLUMNS",
    "FEATURE_COLUMNS",
    "FEATURE_VERSION",
    "ML_MAX_ACCURACY_METERS",
    "ML_MAX_SPEED_MPS",
    "DataQuality",
    "InsufficientDataError",
    "PreparedLocationsV2",
    "_haversine_m",
    "_latlon_to_local_en",
    "prepare_locations",
]
