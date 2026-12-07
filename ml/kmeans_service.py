"""
Canonical K-Means Clustering Service for SmartAssist.
Extracts usual places / stay points with automatic k selection via silhouette scoring.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.services.kmeans_service import (
    ClusterInfo,
    KMeansPointResult,
    KMeansResultV2,
    _choose_k,
    _en_to_latlon,
    _haversine_m,
    fit_kmeans,
)

__all__ = [
    "ClusterInfo",
    "KMeansPointResult",
    "KMeansResultV2",
    "_choose_k",
    "_en_to_latlon",
    "_haversine_m",
    "fit_kmeans",
]

