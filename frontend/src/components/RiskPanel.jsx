/**
 * ML / Movement Risk Assessment Panel for Caregivers.
 *
 * Technical pattern monitoring tool evaluating statistical anomalies in
 * movement routines, spatial clusters (stay points), and data freshness.
 *
 * IMPORTANT: Technical safety monitoring only. NEVER a medical diagnosis
 * or clinical assessment for Alzheimer's disease.
 */

import React, { useEffect, useRef } from 'react'
import {
  Activity,
  AlertTriangle,
  Car,
  CheckCircle2,
  Clock,
  Compass,
  Database,
  Footprints,
  HelpCircle,
  Home,
  Info,
  MapPin,
  RefreshCw,
  RotateCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react'
import L from 'leaflet'
import { formatLocalDateTime, formatDistance, formatRelativeTime, formatSpeed } from '../lib/format'

const DASH = '—'

export default function RiskPanel({ risk, loading, error, onEvaluate = () => {} }) {
  const mapContainerRef = useRef(null)
  const mapInstanceRef = useRef(null)

  // Determine normalized 0-100 gauge score
  const rawScore = risk?.risk_score ?? 0
  const gaugeScore = Math.min(100, Math.max(0, rawScore <= 10 ? Math.round((rawScore / 6) * 100) : Math.round(rawScore)))

  const riskLevel = risk?.risk_level || 'NORMAL'
  const isHigh = riskLevel === 'HIGH'
  const isWarning = riskLevel === 'WARNING'
  const isNormal = riskLevel === 'NORMAL' || riskLevel === 'LOW'

  const confidencePct = risk?.confidence != null ? Math.round(risk.confidence * 100) : 0
  const isInsufficient = risk?.ml_status === 'INSUFFICIENT_DATA'

  const locationsUsed = risk?.ml_locations_used ?? 0
  const locationsRequired = risk?.ml_min_locations_required ?? 20
  const timeSpanMinutes = Math.round(risk?.time_span_minutes ?? 0)

  // Setup Leaflet map for clusters if available and not insufficient
  useEffect(() => {
    if (isInsufficient || !risk?.clusters || risk.clusters.length === 0 || !mapContainerRef.current) {
      if (mapInstanceRef.current) {
        try {
          mapInstanceRef.current.remove()
        } catch {
          // ignore
        }
        mapInstanceRef.current = null
      }
      return
    }

    if (mapInstanceRef.current) {
      try {
        mapInstanceRef.current.remove()
      } catch {
        // ignore
      }
      mapInstanceRef.current = null
    }

    try {
      const firstCluster = risk.clusters[0]
      const centerLat = firstCluster.centroid_lat
      const centerLon = firstCluster.centroid_lon

      const map = L.map(mapContainerRef.current, {
        center: [centerLat, centerLon],
        zoom: 14,
        zoomControl: true,
        attributionControl: false,
      })

      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
      }).addTo(map)

      const bounds = []

      risk.clusters.forEach((c) => {
        const latLng = [c.centroid_lat, c.centroid_lon]
        bounds.push(latLng)

        // Cluster center marker
        const marker = L.circleMarker(latLng, {
          radius: 7,
          fillColor: c.is_home_like ? '#0d9488' : '#0284c7',
          color: '#ffffff',
          weight: 2,
          opacity: 1,
          fillOpacity: 0.9,
        }).addTo(map)

        marker.bindPopup(`
          <div style="font-family: inherit; font-size: 13px;">
            <strong>${c.label}</strong> ${c.is_home_like ? '(Frequent Home Base)' : ''}<br/>
            Dwell time: ${Math.round(c.dwell_share * 100)}%<br/>
            Observations: ${c.visit_count}<br/>
            p95 radius: ${Math.round(c.radius_p95_m)} m
          </div>
        `)

        // p95 radius circle
        if (c.radius_p95_m && c.radius_p95_m > 0) {
          L.circle(latLng, {
            radius: c.radius_p95_m,
            color: c.is_home_like ? '#0d9488' : '#0284c7',
            weight: 1.5,
            dashArray: '4, 4',
            fillColor: c.is_home_like ? '#0d9488' : '#0284c7',
            fillOpacity: 0.1,
          }).addTo(map)
        }
      })

      if (bounds.length > 1) {
        map.fitBounds(bounds, { padding: [25, 25] })
      }

      mapInstanceRef.current = map

      const timer = setTimeout(() => {
        try {
          map.invalidateSize()
        } catch {
          // ignore
        }
      }, 150)

      return () => {
        clearTimeout(timer)
        if (mapInstanceRef.current) {
          try {
            mapInstanceRef.current.remove()
          } catch {
            // ignore
          }
          mapInstanceRef.current = null
        }
      }
    } catch {
      // Leaflet mock fallback in test environments
    }
  }, [risk?.clusters, isInsufficient])

  // Transport mode helper
  const renderTransportBadge = (mode, speedKmh) => {
    const m = (mode || 'STATIONARY').toUpperCase()
    let icon = <Activity className="w-4 h-4 text-teal-600" />
    let label = 'Stationary'

    if (m === 'WALKING') {
      icon = <Footprints className="w-4 h-4 text-teal-600" />
      label = 'Walking'
    } else if (m === 'RUNNING') {
      icon = <Activity className="w-4 h-4 text-sky-600" />
      label = 'Running / Jogging'
    } else if (m === 'BIKE_OR_TWO_WHEELER') {
      icon = <Zap className="w-4 h-4 text-amber-600" />
      label = 'Cycling / Two-Wheeler'
    } else if (m === 'CAR_OR_BUS' || m === 'TRAIN_OR_FAST') {
      icon = <Car className="w-4 h-4 text-rose-600" />
      label = 'Vehicle Transit'
    }

    return (
      <div className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-slate-100 rounded-lg text-xs font-medium text-slate-700">
        {icon}
        <span>{label}</span>
        {speedKmh > 0 && <span className="text-slate-500 font-normal">({speedKmh} km/h)</span>}
      </div>
    )
  }

  return (
    <section aria-label="ML risk assessment" className="space-y-6">
      {/* Header bar */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold text-slate-900">Movement Pattern & Risk Analysis</h2>
            <span className="px-2 py-0.5 text-xs font-semibold bg-teal-50 text-teal-700 rounded-full border border-teal-200">
              Technical Monitoring
            </span>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Statistical behavioral baseline analysis using K-Means spatial clustering and Isolation Forest anomaly detection.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onEvaluate}
            disabled={loading}
            data-testid="run-analysis-btn"
            className="inline-flex items-center gap-2 px-4 py-2 bg-teal-600 hover:bg-teal-700 disabled:bg-slate-300 text-white rounded-xl font-medium text-sm transition shadow-sm focus:outline-none focus:ring-2 focus:ring-teal-500 focus:ring-offset-2"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            {loading ? 'Evaluating...' : 'Run analysis'}
          </button>
        </div>
      </div>

      {loading && !risk && (
        <div data-testid="risk-loading" className="p-8 text-center bg-white rounded-2xl border border-slate-200 shadow-sm">
          <RefreshCw className="w-8 h-8 text-teal-600 animate-spin mx-auto mb-3" />
          <p className="text-sm font-medium text-slate-700">Evaluating movement patterns & telemetry...</p>
          <p className="text-xs text-slate-500 mt-1">Checking spatial clusters, speed, and trajectory anomalies.</p>
        </div>
      )}

      {error && (
        <div data-testid="risk-error" className="p-4 bg-rose-50 border border-rose-200 rounded-2xl text-rose-700 text-sm flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 flex-shrink-0 mt-0.5 text-rose-600" />
          <div>
            <p className="font-semibold">Analysis Error</p>
            <p>{error}</p>
          </div>
        </div>
      )}

      {risk && (
        <>
          {/* Main Hero Card: 0-100 Gauge + Level Chip + Confidence */}
          <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm">
            <div className="grid grid-cols-1 md:grid-cols-12 gap-6 items-center">
              {/* Circular Gauge */}
              <div className="md:col-span-4 flex flex-col items-center justify-center">
                <div className="relative w-36 h-36 flex items-center justify-center">
                  <svg className="w-full h-full transform -rotate-90" viewBox="0 0 100 100">
                    {/* Background track circle */}
                    <circle
                      cx="50"
                      cy="50"
                      r="40"
                      className="text-slate-100"
                      strokeWidth="10"
                      stroke="currentColor"
                      fill="transparent"
                    />
                    {/* Animated progression arc */}
                    <circle
                      cx="50"
                      cy="50"
                      r="40"
                      strokeDasharray={251.3}
                      strokeDashoffset={251.3 - (251.3 * gaugeScore) / 100}
                      strokeLinecap="round"
                      strokeWidth="10"
                      stroke={isHigh ? '#f43f5e' : isWarning ? '#f59e0b' : '#0d9488'}
                      fill="transparent"
                      className="transition-all duration-1000 ease-out"
                    />
                  </svg>
                  {/* Gauge score text in center */}
                  <div className="absolute inset-0 flex flex-col items-center justify-center">
                    <span className="text-3xl font-extrabold text-slate-900 tracking-tight">{gaugeScore}</span>
                    <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Score / 100</span>
                  </div>
                </div>

                <div className="mt-3 text-center">
                  <span className="text-xs text-slate-400">Technical Risk Index</span>
                </div>
              </div>

              {/* Status details & chips */}
              <div className="md:col-span-8 space-y-4">
                <div className="flex flex-wrap items-center gap-3">
                  <div
                    data-testid="risk-level"
                    className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-sm font-bold shadow-sm ${
                      isHigh
                        ? 'bg-rose-100 text-rose-800 border border-rose-300'
                        : isWarning
                        ? 'bg-amber-100 text-amber-800 border border-amber-300'
                        : 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                    }`}
                  >
                    <span className={`w-2.5 h-2.5 rounded-full ${isHigh ? 'bg-rose-500' : isWarning ? 'bg-amber-500' : 'bg-emerald-500'}`} />
                    <span>{isHigh ? 'HIGH RISK' : isWarning ? 'WARNING' : 'LOW RISK'}</span>
                  </div>

                  <span className="inline-flex items-center gap-1 px-3 py-1 bg-slate-100 text-slate-700 text-xs font-semibold rounded-full border border-slate-200">
                    <ShieldCheck className="w-3.5 h-3.5 text-teal-600" />
                    {confidencePct}% confidence
                  </span>

                  {renderTransportBadge(risk.transport_mode, risk.movement_analysis?.speed_kmh ?? 0)}
                </div>

                <p className="text-sm text-slate-600 leading-relaxed">
                  {isHigh
                    ? 'Multiple anomalous movement patterns or boundary violations detected. Heightened caregiver monitoring advised.'
                    : isWarning
                    ? 'One or more movement parameters deviate moderately from habitual routine.'
                    : 'Movement parameters are consistent with patient baseline patterns.'}
                </p>

                <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-slate-500 pt-2 border-t border-slate-100">
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="w-4 h-4 text-slate-400" />
                    Last evaluated: {risk.evaluated_at ? formatLocalDateTime(risk.evaluated_at) : DASH}
                  </span>
                  <span>
                    Status: <strong className="text-slate-700">{risk.tracking_status || 'LIVE'}</strong>
                  </span>
                  <span>
                    Geofence:{' '}
                    <strong className={risk.geofence_status === 'OUTSIDE' ? 'text-rose-600' : 'text-emerald-600'}>
                      {risk.geofence_status || 'INSIDE'}
                    </strong>
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* If INSUFFICIENT DATA State: Honest Progress Card */}
          {isInsufficient ? (
            <div data-testid="ml-insufficient-data" className="bg-slate-50 p-6 rounded-2xl border border-slate-200 space-y-4">
              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-xl bg-teal-100 text-teal-700 flex items-center justify-center flex-shrink-0">
                  <Database className="w-5 h-5" />
                </div>
                <div className="flex-1">
                  <h3 className="text-base font-bold text-slate-900">Building Habitual Routine Baseline</h3>
                  <p className="text-sm text-slate-600 mt-1">
                    Need at least 20 location points over 2 hours to learn routine (have {locationsUsed} points over {timeSpanMinutes} min).
                  </p>
                </div>
              </div>

              {/* Progress bar toward 20 points */}
              <div className="space-y-1.5">
                <div className="flex justify-between text-xs font-semibold text-slate-700">
                  <span>Data collection progress</span>
                  <span>
                    {locationsUsed} / {locationsRequired} points ({Math.min(100, Math.round((locationsUsed / locationsRequired) * 100))}%)
                  </span>
                </div>
                <div className="w-full h-3 bg-slate-200 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-teal-600 rounded-full transition-all duration-500"
                    style={{ width: `${Math.min(100, (locationsUsed / locationsRequired) * 100)}%` }}
                  />
                </div>
              </div>

              <div className="p-3 bg-white rounded-xl border border-slate-200 text-xs text-slate-500 flex items-center gap-2">
                <Info className="w-4 h-4 text-teal-600 flex-shrink-0" />
                <span>
                  Basic safety monitoring (safe zones and emergency SOS) remains fully functional while behavioral routine models accumulate observations.
                </span>
              </div>
            </div>
          ) : (
            /* Sufficient Data Content Grid */
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {/* Factors Breakdown Card */}
              <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                    <Activity className="w-4 h-4 text-teal-600" />
                    Active Signals & Factor Breakdown
                  </h3>
                  <span className="text-xs font-medium text-slate-500">
                    {risk.risk_factors?.length ?? 0} signal(s) active
                  </span>
                </div>

                {risk.factor_details && risk.factor_details.length > 0 ? (
                  <ul data-testid="risk-factors" className="space-y-2.5">
                    {risk.factor_details.map((detail, idx) => (
                      <li
                        key={idx}
                        className="flex items-start gap-2.5 p-2.5 bg-slate-50 rounded-xl text-sm text-slate-700 border border-slate-100"
                      >
                        <AlertTriangle className="w-4 h-4 text-amber-500 flex-shrink-0 mt-0.5" />
                        <span>{detail}</span>
                      </li>
                    ))}
                  </ul>
                ) : risk.risk_factors && risk.risk_factors.length > 0 ? (
                  <ul data-testid="risk-factors" className="space-y-2.5">
                    {risk.risk_factors.map((factor) => (
                      <li
                        key={factor}
                        className="flex items-start gap-2.5 p-2.5 bg-slate-50 rounded-xl text-sm text-slate-700 border border-slate-100"
                      >
                        <AlertTriangle className="w-4 h-4 text-amber-500 flex-shrink-0 mt-0.5" />
                        <span>{factor.replaceAll('_', ' ')}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-xl flex items-center gap-2 text-emerald-800 text-sm">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0" />
                    <span>All technical movement signals are within normal baseline ranges.</span>
                  </div>
                )}

                {/* Raw ML details compatibility */}
                <div data-testid="ml-details" className="pt-3 border-t border-slate-100 text-xs text-slate-500 space-y-1">
                  {risk.kmeans && (
                    <p>
                      Movement cluster: {risk.kmeans.cluster_id} of {risk.kmeans.cluster_count} (
                      {Math.round(risk.kmeans.distance_to_centroid_meters)} m from its center)
                      {risk.kmeans.far_from_known_pattern ? ' — far from known pattern' : ''}
                    </p>
                  )}
                  {risk.isolation_forest && (
                    <p>
                      Anomaly detection: {risk.isolation_forest.is_anomaly ? 'unusual' : 'normal'} (score{' '}
                      {risk.isolation_forest.anomaly_score?.toFixed(3) ?? '0.000'})
                    </p>
                  )}
                </div>
              </div>

              {/* Movement Analysis Card */}
              <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                    <Compass className="w-4 h-4 text-teal-600" />
                    Movement Kinematics
                  </h3>
                  <span className="text-xs text-slate-500">Spatial-temporal vectors</span>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <p className="text-xs text-slate-500 font-medium">Path Tortuosity</p>
                    <p className="text-lg font-bold text-slate-900 mt-1">
                      {risk.movement_analysis?.tortuosity?.toFixed(2) ?? '1.00'}
                    </p>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      {risk.movement_analysis?.tortuosity > 2.0 ? 'Erratic looping' : 'Direct path'}
                    </p>
                  </div>

                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <p className="text-xs text-slate-500 font-medium">Radius of Gyration</p>
                    <p className="text-lg font-bold text-slate-900 mt-1">
                      {Math.round(risk.movement_analysis?.radius_of_gyration_m ?? 0)} m
                    </p>
                    <p className="text-[11px] text-slate-400 mt-0.5">Spread of recent fixes</p>
                  </div>

                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <p className="text-xs text-slate-500 font-medium">Direction Changes</p>
                    <p className="text-lg font-bold text-slate-900 mt-1">
                      {Math.round(risk.movement_analysis?.direction_changes_deg ?? 0)}°
                    </p>
                    <p className="text-[11px] text-slate-400 mt-0.5">Turn angle variability</p>
                  </div>

                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <p className="text-xs text-slate-500 font-medium">Current Speed</p>
                    <p className="text-lg font-bold text-slate-900 mt-1">
                      {risk.movement_analysis?.speed_kmh?.toFixed(1) ?? '0.0'} km/h
                    </p>
                    <p className="text-[11px] text-slate-400 mt-0.5">Reported velocity</p>
                  </div>
                </div>

                {/* Sensor Data Quality Gate */}
                {risk.data_quality && (
                  <div className="pt-3 border-t border-slate-100">
                    <p className="text-xs font-semibold text-slate-700 mb-2 flex items-center gap-1.5">
                      <Database className="w-3.5 h-3.5 text-teal-600" />
                      Sensor Data Quality Gate
                    </p>
                    <div className="grid grid-cols-3 gap-2 text-center text-xs">
                      <div className="p-2 bg-slate-50 rounded-lg">
                        <span className="text-slate-400 block text-[10px]">Usable Fixes</span>
                        <strong className="text-slate-700">{risk.data_quality.usable_count}</strong>
                      </div>
                      <div className="p-2 bg-slate-50 rounded-lg">
                        <span className="text-slate-400 block text-[10px]">Glitch Teleports</span>
                        <strong className="text-slate-700">{risk.data_quality.dropped_teleport}</strong>
                      </div>
                      <div className="p-2 bg-slate-50 rounded-lg">
                        <span className="text-slate-400 block text-[10px]">Time Horizon</span>
                        <strong className="text-slate-700">{Math.round(risk.data_quality.time_span_minutes)}m</strong>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Usual Places (K-Means Clusters) & Cluster Mini Map */}
          {!isInsufficient && (
            <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <div>
                  <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                    <MapPin className="w-4 h-4 text-teal-600" />
                    Usual Places & Habitual Stay Points
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Metric-projected stay clusters identified by K-Means silhouette optimization.
                  </p>
                </div>
                <span className="text-xs font-semibold text-teal-700 bg-teal-50 px-2.5 py-1 rounded-full border border-teal-200 self-start sm:self-auto">
                  {risk.clusters?.length ?? 0} Habitual Place(s)
                </span>
              </div>

              {risk.clusters && risk.clusters.length > 0 ? (
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
                  {/* Cluster listing */}
                  <div className="lg:col-span-5 space-y-3">
                    {risk.clusters.map((c) => (
                      <div
                        key={c.cluster_id}
                        className={`p-3.5 rounded-xl border text-sm transition ${
                          c.is_home_like
                            ? 'bg-teal-50/50 border-teal-200 text-teal-950'
                            : 'bg-slate-50 border-slate-200 text-slate-800'
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <strong className="font-bold flex items-center gap-1.5">
                            {c.is_home_like && <Home className="w-4 h-4 text-teal-600" />}
                            {c.label}
                          </strong>
                          <span className="text-xs font-bold px-2 py-0.5 bg-white rounded-md border border-slate-200 text-slate-700">
                            {Math.round(c.dwell_share * 100)}% dwell
                          </span>
                        </div>

                        <div className="mt-2 grid grid-cols-2 gap-2 text-xs text-slate-500">
                          <div>
                            <span>Observations: </span>
                            <strong className="text-slate-700">{c.visit_count}</strong>
                          </div>
                          <div>
                            <span>p95 Radius: </span>
                            <strong className="text-slate-700">{Math.round(c.radius_p95_m)} m</strong>
                          </div>
                        </div>

                        {c.typical_hours && c.typical_hours.length > 0 && (
                          <div className="mt-2 text-xs text-slate-500 flex items-center gap-1">
                            <Clock className="w-3.5 h-3.5 text-slate-400" />
                            <span>Typical hours: {c.typical_hours.map((h) => `${h}:00`).join(', ')}</span>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>

                  {/* Leaflet Cluster Map */}
                  <div className="lg:col-span-7">
                    <div
                      ref={mapContainerRef}
                      className="w-full h-64 rounded-xl border border-slate-200 overflow-hidden bg-slate-100"
                      aria-label="Clusters Map"
                    />
                    <p className="text-[11px] text-slate-400 mt-1.5 text-center">
                      Markers show cluster centroids; dashed circles represent the 95th percentile habituation radius.
                    </p>
                  </div>
                </div>
              ) : (
                <div className="p-6 text-center bg-slate-50 rounded-xl border border-dashed border-slate-200 text-slate-500 text-sm">
                  <MapPin className="w-8 h-8 text-slate-300 mx-auto mb-2" />
                  <p className="font-medium text-slate-700">No Habitual Clusters Identified</p>
                  <p className="text-xs text-slate-400 mt-1">
                    Clusters are automatically extracted as repeated dwell points are recorded.
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Prominent Non-Medical Disclaimer */}
          <div
            data-testid="risk-disclaimer"
            className="p-3.5 bg-slate-50 border border-slate-200 rounded-xl text-center text-xs text-slate-500 italic"
          >
            Technical safety monitoring only. NOT a medical diagnosis, clinical Alzheimer's assessment, or emergency dispatch service.
          </div>
        </>
      )}
    </section>
  )
}
