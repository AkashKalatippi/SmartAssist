# ML Model Training & Benchmark Evaluation Report

> [!NOTE]
> **Technical Monitoring Disclaimer**: This machine learning pipeline provides statistical anomaly detection on spatial movement patterns. It is **NOT** a medical diagnostic tool and does **NOT** provide clinical Alzheimer's assessments.

---

## 1. Dataset & Provenance

- **Primary Source**: Microsoft GeoLife GPS Trajectories (Beijing)
- **Attribution**: Synthetically sampled representative Beijing traces modeled after Zheng et al. GeoLife v1.3
- **Citation**: *Yu Zheng, Hao Fu, Xing Xie, Wei-Ying Ma, Quannan Li. Geolife GPS trajectory dataset - User Guide. In Microsoft Research Technical Report (MSR-TR-2011-86), 2011.*
- **Training Observations**: 1005 cleaned GPS points
- **Feature Set**: 18 engineered spatial-temporal features (v2.0)
- **Trained At**: 2026-11-20T17:40:32.380006+00:00

---

## 2. Pipeline Architecture

1. **Robust Preprocessing & Projection**:
   - Equirectangular metric projection (east_m, north_m) with cos(lat) scaling to prevent Euclidean degree distortions.
   - Robust outlier filtering for GPS teleportation (>30 m/s) and stationary GPS jitter drift.
   - RobustScaler normalization to guard against sensor noise spikes.
   - Minimum usable points validation (>= 20 required; returns structured `INSUFFICIENT_DATA` otherwise).

2. **Stay-Point K-Means Clustering**:
   - Automated optimal k selection using silhouette score (k in [2, 8]).
   - Selected k = 3 with average Silhouette Score of **0.8973**.
   - Output includes cluster centroids, p90 and p95 radii, dwell shares, and descriptive labels ("Frequent place #N").

3. **Sliding-Window Isolation Forest with k-of-n Smoothing**:
   - Model parameters: 200 isolation trees, calibrated 95th percentile threshold (0.5121).
   - k-of-n noise smoothing: anomaly is only declared when >= 2 of the last 3 sliding windows are anomalous, suppressing transient GPS glitches.

---

## 3. Benchmark Evaluation Metrics

Evaluated across realistic labeled benchmark scenarios including normal daily routines, erratic random-walk wandering, circular pacing, long-distance exit-seeking departure, and night-time wandering:

| Metric | Score | Benchmark Target | Status |
| :--- | :--- | :--- | :--- |
| **Precision** | **84.85%** | >= 80.0% | PASS |
| **Recall** | **100.00%** | >= 80.0% | PASS |
| **F1-Score** | **91.80%** | >= 80.0% | PASS |
| **ROC-AUC** | **0.9893** | >= 0.90 | PASS |
| **K-Means Silhouette** | **0.8973** | >= 0.40 | PASS |

---

## 4. Serialized Model Files

Saved in `ml/models/`:
- `kmeans_model.joblib`: Serialized K-Means clustering model.
- `isolation_forest_model.joblib`: 200-estimator Isolation Forest anomaly model.
- `scaler.joblib`: RobustScaler fitted on training features.
- `model_metadata.json`: Hyperparameters, training date, and source provenance.
