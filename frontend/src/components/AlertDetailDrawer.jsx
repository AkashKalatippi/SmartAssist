import { useEffect, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  X,
  AlertTriangle,
  ShieldAlert,
  Activity,
  Clock,
  CheckCircle2,
  AlertOctagon,
  HeartPulse,
  MapPin,
  ExternalLink,
  PhoneCall,
  User,
  Battery,
  Compass,
} from 'lucide-react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

import {
  getAlertTitle,
  getSeverityStyle,
  getStatusStyle,
  normalizeAlertType,
} from '../lib/alerts'
import {
  formatCoordinates,
  formatDistance,
  formatLocalDateTime,
  formatRelativeTime,
  formatFriendlyEnum,
} from '../lib/format'

function getAlertIcon(type) {
  const norm = normalizeAlertType(type)
  switch (norm) {
    case 'LEFT_SAFE_ZONE':
      return ShieldAlert
    case 'ABNORMAL_MOVEMENT':
      return Activity
    case 'HIGH_RISK':
      return AlertTriangle
    case 'LOCATION_UPDATES_STOPPED':
      return Clock
    case 'UPDATES_RESUMED':
      return CheckCircle2
    case 'LOW_BATTERY':
    case 'CRITICAL_BATTERY':
      return Battery
    case 'SOS':
      return AlertOctagon
    case 'SOS_CANCELLED':
      return CheckCircle2
    case 'MEDICATION_MISSED':
      return HeartPulse
    case 'VEHICLE_TRAVEL':
    case 'OVERSPEED':
      return Compass
    default:
      return AlertTriangle
  }
}

export default function AlertDetailDrawer({
  alert,
  patient,
  onClose,
  onAcknowledge,
  onResolve,
  busyAlertId,
}) {
  const mapContainerRef = useRef(null)
  const mapInstanceRef = useRef(null)

  const hasCoords =
    alert?.latitude !== null &&
    alert?.latitude !== undefined &&
    alert?.longitude !== null &&
    alert?.longitude !== undefined &&
    !isNaN(Number(alert.latitude)) &&
    !isNaN(Number(alert.longitude))

  const lat = hasCoords ? Number(alert.latitude) : null
  const lng = hasCoords ? Number(alert.longitude) : null

  // Mini-map initialization
  useEffect(() => {
    if (!alert || !hasCoords || !mapContainerRef.current) return

    // Clean up existing map instance if any
    if (mapInstanceRef.current) {
      try {
        mapInstanceRef.current.remove()
      } catch {
        // ignore
      }
      mapInstanceRef.current = null
    }

    try {
      const map = L.map(mapContainerRef.current, {
        center: [lat, lng],
        zoom: 15,
        zoomControl: false,
        attributionControl: false,
      })

      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
      }).addTo(map)

      const marker = L.circleMarker([lat, lng], {
        radius: 8,
        fillColor: '#f43f5e',
        color: '#ffffff',
        weight: 2,
        opacity: 1,
        fillOpacity: 0.9,
      }).addTo(map)

      marker.bindPopup(`<strong>${getAlertTitle(alert.alert_type)}</strong><br/>${alert.reason || ''}`)

      mapInstanceRef.current = map

      const timer = setTimeout(() => {
        try {
          map.invalidateSize()
        } catch {
          // ignore
        }
      }, 200)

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
      // Map init fallback
    }
  }, [alert, hasCoords, lat, lng])

  if (!alert) return null

  const IconComponent = getAlertIcon(alert.alert_type)
  const isBusy = busyAlertId === alert.id

  // Extract evidence details
  let distanceEvidence = null
  let speedEvidence = null
  let batteryEvidence = null

  if (alert.reason) {
    const distMatch = alert.reason.match(/(\d+(\.\d+)?)\s*(m|meters|km)/i)
    if (distMatch) distanceEvidence = `${distMatch[1]} ${distMatch[3]}`

    const speedMatch = alert.reason.match(/(\d+(\.\d+)?)\s*(km\/h|m\/s)/i)
    if (speedMatch) speedEvidence = `${speedMatch[1]} ${speedMatch[3]}`

    const batMatch = alert.reason.match(/(\d+)\s*%/i)
    if (batMatch) batteryEvidence = `${batMatch[1]}%`
  }

  if (alert.related_risk_event) {
    if (alert.related_risk_event.includes('battery=')) {
      const b = alert.related_risk_event.split('battery=')[1]?.split(';')[0]
      if (b) batteryEvidence = `${b}%`
    }
  }

  return (
    <AnimatePresence>
      <div
        className="fixed inset-0 z-50 overflow-hidden bg-slate-900/40 backdrop-blur-xs flex justify-end"
        role="dialog"
        aria-modal="true"
        aria-labelledby="alert-drawer-title"
      >
        {/* Backdrop click to close */}
        <div className="absolute inset-0" onClick={onClose} aria-hidden="true" />

        <motion.div
          initial={{ x: '100%' }}
          animate={{ x: 0 }}
          exit={{ x: '100%' }}
          transition={{ type: 'spring', damping: 26, stiffness: 280 }}
          className="relative w-full max-w-md bg-white h-full shadow-2xl flex flex-col z-10 border-l border-slate-200"
        >
          {/* Header */}
          <div className="p-4 border-b border-slate-100 flex items-start justify-between bg-slate-50/60">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-rose-50 text-rose-600 flex items-center justify-center border border-rose-100 shrink-0">
                <IconComponent className="w-5 h-5" />
              </div>
              <div>
                <h3 id="alert-drawer-title" className="text-sm font-bold text-slate-800 m-0">
                  {getAlertTitle(alert.alert_type)}
                </h3>
                <div className="flex items-center gap-2 mt-1">
                  <span
                    className={`px-2 py-0.5 rounded-md text-[11px] font-black uppercase tracking-wider border ${getSeverityStyle(
                      alert.severity,
                    )}`}
                  >
                    {alert.severity}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-md text-[11px] font-bold border ${getStatusStyle(
                      alert.status,
                    )}`}
                  >
                    {formatFriendlyEnum(alert.status)}
                  </span>
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer"
              aria-label="Close alert details"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          {/* Body */}
          <div className="p-4 space-y-4 overflow-y-auto flex-1 text-xs">
            {/* Patient Context */}
            {patient && (
              <div className="p-3 bg-teal-50/60 rounded-xl border border-teal-100/80 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <User className="w-4 h-4 text-teal-600" />
                  <div>
                    <span className="text-[10px] uppercase font-bold text-teal-700 block">
                      Patient
                    </span>
                    <strong className="text-slate-800 font-bold">{patient.name}</strong>
                  </div>
                </div>
                {patient.emergency_contact_phone && (
                  <a
                    href={`tel:${patient.emergency_contact_phone}`}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-teal-600 text-white font-bold text-[11px] hover:bg-teal-700 transition-colors shadow-xs"
                    title={`Call emergency contact: ${patient.emergency_contact_name || 'Contact'}`}
                  >
                    <PhoneCall className="w-3.5 h-3.5" />
                    Call Contact
                  </a>
                )}
              </div>
            )}

            {/* Time */}
            <div className="p-3 bg-slate-50 rounded-xl border border-slate-200/60 space-y-1">
              <span className="text-slate-400 block font-semibold text-[10px] uppercase tracking-wider">
                Event Timestamp
              </span>
              <div className="flex items-center justify-between text-slate-800">
                <span className="font-bold">{formatLocalDateTime(alert.occurred_at)}</span>
                <span className="text-slate-500 font-medium">
                  {formatRelativeTime(alert.occurred_at)}
                </span>
              </div>
            </div>

            {/* Message / Reason */}
            <div className="space-y-1">
              <span className="text-slate-400 block font-semibold text-[10px] uppercase tracking-wider">
                Alert Description & Reason
              </span>
              <p className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-slate-700 leading-relaxed font-medium m-0">
                {alert.reason || 'No detailed reason provided.'}
              </p>
            </div>

            {/* Evidence & Telemetry Metrics */}
            <div className="space-y-1.5">
              <span className="text-slate-400 block font-semibold text-[10px] uppercase tracking-wider">
                Technical Evidence
              </span>
              <div className="grid grid-cols-2 gap-2">
                <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-200/60">
                  <span className="text-[10px] text-slate-400 block">Coordinates</span>
                  <span className="font-bold text-slate-800">
                    {hasCoords ? formatCoordinates(lat, lng) : 'Not reported'}
                  </span>
                </div>
                <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-200/60">
                  <span className="text-[10px] text-slate-400 block">Distance Evidence</span>
                  <span className="font-bold text-slate-800">
                    {distanceEvidence || 'Within normal range'}
                  </span>
                </div>
                {speedEvidence && (
                  <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-200/60">
                    <span className="text-[10px] text-slate-400 block">Speed</span>
                    <span className="font-bold text-slate-800">{speedEvidence}</span>
                  </div>
                )}
                {batteryEvidence && (
                  <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-200/60">
                    <span className="text-[10px] text-slate-400 block">Battery Level</span>
                    <span className="font-bold text-rose-600">{batteryEvidence}</span>
                  </div>
                )}
              </div>
            </div>

            {/* Mini Map */}
            {hasCoords && (
              <div className="space-y-1.5">
                <span className="text-slate-400 block font-semibold text-[10px] uppercase tracking-wider">
                  Incident Location
                </span>
                <div
                  ref={mapContainerRef}
                  className="w-full h-44 rounded-xl border border-slate-200 overflow-hidden bg-slate-100 z-0"
                />
                <div className="flex items-center gap-2 pt-1">
                  <a
                    href={`https://www.google.com/maps?q=${lat},${lng}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex-1 inline-flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-[11px] transition-colors"
                  >
                    <ExternalLink className="w-3 h-3" /> Google Maps
                  </a>
                  <a
                    href={`https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=16/${lat}/${lng}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex-1 inline-flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-[11px] transition-colors"
                  >
                    <ExternalLink className="w-3 h-3" /> OpenStreetMap
                  </a>
                </div>
              </div>
            )}
          </div>

          {/* Action Footer */}
          <div className="p-4 border-t border-slate-200 bg-slate-50/80 space-y-2">
            {alert.status === 'ACTIVE' && (
              <button
                type="button"
                disabled={isBusy}
                onClick={() => onAcknowledge(alert.id)}
                className="w-full py-2.5 px-4 rounded-xl bg-amber-500 hover:bg-amber-600 disabled:opacity-50 text-white font-bold text-xs transition-colors shadow-xs cursor-pointer flex items-center justify-center gap-1.5"
              >
                <CheckCircle2 className="w-4 h-4" />
                {isBusy ? 'Updating...' : 'Acknowledge Alert'}
              </button>
            )}
            {(alert.status === 'ACTIVE' || alert.status === 'ACKNOWLEDGED') && (
              <button
                type="button"
                disabled={isBusy}
                onClick={() => onResolve(alert.id)}
                className="w-full py-2.5 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-bold text-xs transition-colors shadow-xs cursor-pointer flex items-center justify-center gap-1.5"
              >
                <CheckCircle2 className="w-4 h-4" />
                {isBusy ? 'Updating...' : 'Resolve Alert'}
              </button>
            )}
            {alert.status === 'RESOLVED' && (
              <div className="p-2 rounded-xl bg-emerald-50 text-emerald-800 text-center font-bold text-xs border border-emerald-200 flex items-center justify-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                Alert is Resolved
              </div>
            )}
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  )
}

