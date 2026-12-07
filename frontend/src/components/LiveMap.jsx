import { useEffect, useRef, useState, useCallback } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { DEFAULT_TILE_URL, DEFAULT_ATTRIBUTION, getCurrentLocation } from '../lib/mapConfig'
import { Compass, RefreshCw, AlertCircle, MapPinOff, Battery, BatteryCharging } from 'lucide-react'
import { formatRelativeTime, formatLocalTime } from '../lib/format'

export function getTransportModeColor(mode) {
  switch (mode) {
    case 'STATIONARY':
      return '#94a3b8' // slate
    case 'WALKING':
      return '#10b981' // green
    case 'RUNNING':
      return '#0d9488' // teal
    case 'BIKE_OR_TWO_WHEELER':
      return '#f59e0b' // orange
    case 'CAR_OR_BUS':
      return '#8b5cf6' // purple
    case 'TRAIN_OR_FAST':
      return '#ef4444' // red
    default:
      return '#10b981' // green
  }
}

// Fix Vite bundler Leaflet default marker icon resolution
import iconRetinaUrl from 'leaflet/dist/images/marker-icon-2x.png'
import iconUrl from 'leaflet/dist/images/marker-icon.png'
import shadowUrl from 'leaflet/dist/images/marker-shadow.png'

delete L.Icon.Default.prototype._getIconUrl
L.Icon.Default.mergeOptions({
  iconRetinaUrl,
  iconUrl,
  shadowUrl,
})

// Custom patient colored markers
function createColoredIcon(color = 'emerald', pulse = false) {
  const colorMap = {
    green: '#10b981', // INSIDE
    emerald: '#10b981',
    red: '#ef4444',   // OUTSIDE
    amber: '#f59e0b', // STALE
    yellow: '#f59e0b',
    gray: '#94a3b8',  // NO_LOCATION / NEVER_REPORTED
    slate: '#94a3b8',
    blue: '#0284c7',  // Selected / Draft
    caregiver: '#3b82f6', // Caregiver "You are here"
  }
  const hex = colorMap[color] || colorMap.green
  const pulseClass = pulse ? 'leaflet-pulsing-marker' : ''

  return L.divIcon({
    className: `custom-live-marker ${pulseClass}`,
    html: `
      <div style="
        position: relative;
        width: 30px;
        height: 30px;
        display: flex;
        align-items: center;
        justify-content: center;
      ">
        ${pulse ? `<div style="
          position: absolute;
          inset: -6px;
          border-radius: 9999px;
          background-color: ${hex};
          opacity: 0.5;
          animation: ping 1.5s cubic-bezier(0, 0, 0.2, 1) infinite;
        "></div>` : ''}
        <div style="
          width: 24px;
          height: 24px;
          border-radius: 9999px;
          background-color: ${hex};
          border: 3px solid white;
          box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3);
          display: flex;
          align-items: center;
          justify-content: center;
        ">
          <div style="width: 8px; height: 8px; border-radius: 9999px; background: white;"></div>
        </div>
      </div>
    `,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    popupAnchor: [0, -18],
  })
}

function createCaregiverIcon() {
  return L.divIcon({
    className: 'custom-caregiver-marker',
    html: `
      <div style="position: relative; width: 24px; height: 24px; display: flex; align-items: center; justify-content: center;">
        <div style="position: absolute; inset: -4px; border-radius: 9999px; background-color: #3b82f6; opacity: 0.3; animation: ping 2s cubic-bezier(0, 0, 0.2, 1) infinite;"></div>
        <div style="width: 18px; height: 18px; border-radius: 9999px; background-color: #2563eb; border: 2.5px solid white; box-shadow: 0 2px 4px rgba(0,0,0,0.3);"></div>
      </div>
    `,
    iconSize: [24, 24],
    iconAnchor: [12, 12],
    popupAnchor: [0, -14],
  })
}

/**
 * LiveMap component powered by Leaflet.
 * Container is isolated so Leaflet's internal z-indexes cannot bleed out and cover modals.
 */
export default function LiveMap({
  patients = [],
  selectedPatientId = null,
  onSelectPatient = null,
  safeZones = [],
  trailLocations = [],
  draftCenter = null,
  draftRadiusMeters = null,
  editable = false,
  onDraftCenterChange = null,
  height = '420px',
  zoom = 15,
  showControls = true,
  lastUpdatedTimestamp = null,
}) {
  const containerRef = useRef(null)
  const mapRef = useRef(null)
  const tileLayerRef = useRef(null)
  const markersRef = useRef({})
  const circlesRef = useRef([])
  const trailPolylinesRef = useRef([])
  const draftMarkerRef = useRef(null)
  const draftCircleRef = useRef(null)
  const caregiverMarkerRef = useRef(null)
  const initialFitDoneRef = useRef(false)
  const prevPatientIdsKeyRef = useRef('')

  const [tileError, setTileError] = useState(false)
  const [caregiverPos, setCaregiverPos] = useState(null)
  const [showCaregiverLocation, setShowCaregiverLocation] = useState(false)
  const [locatingError, setLocatingError] = useState('')
  const [secondsAgo, setSecondsAgo] = useState(0)

  // Track seconds since last update
  useEffect(() => {
    const updateTimer = () => {
      if (lastUpdatedTimestamp) {
        setSecondsAgo(Math.max(0, Math.floor((Date.now() - lastUpdatedTimestamp) / 1000)))
      }
    }
    updateTimer()
    const interval = setInterval(updateTimer, 1000)
    return () => clearInterval(interval)
  }, [lastUpdatedTimestamp])

  // 1. Initialize Leaflet Map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const initialCenter = draftCenter && typeof draftCenter.latitude === 'number'
      ? [draftCenter.latitude, draftCenter.longitude]
      : [12.9716, 77.5946]

    const map = L.map(containerRef.current, {
      center: initialCenter,
      zoom,
      zoomControl: true,
      attributionControl: true,
      tap: false,
      touchZoom: true,
    })

    const tileLayer = L.tileLayer(DEFAULT_TILE_URL, {
      attribution: DEFAULT_ATTRIBUTION,
      maxZoom: 19,
    })

    tileLayer.on('tileerror', () => {
      setTileError(true)
    })
    tileLayer.on('tileload', () => {
      setTileError(false)
    })

    tileLayer.addTo(map)
    tileLayerRef.current = tileLayer
    mapRef.current = map

    // Invalidate size immediately and after transitions
    setTimeout(() => {
      if (mapRef.current) mapRef.current.invalidateSize()
    }, 100)
    setTimeout(() => {
      if (mapRef.current) mapRef.current.invalidateSize()
    }, 400)

    let resizeObserver = null
    if (typeof ResizeObserver !== 'undefined' && containerRef.current) {
      resizeObserver = new ResizeObserver(() => {
        if (mapRef.current) {
          mapRef.current.invalidateSize()
        }
      })
      resizeObserver.observe(containerRef.current)
    }

    return () => {
      if (resizeObserver) resizeObserver.disconnect()
      map.remove()
      mapRef.current = null
      tileLayerRef.current = null
      markersRef.current = {}
      circlesRef.current = []
      draftMarkerRef.current = null
      draftCircleRef.current = null
      caregiverMarkerRef.current = null
      trailPolylinesRef.current.forEach((p) => {
        try { p.remove() } catch (err) { console.debug('Polyline cleanup skipped:', err?.message) }
      })
      trailPolylinesRef.current = []
      initialFitDoneRef.current = false
    }
  }, [zoom, draftCenter])

  // 2. Click handler for draft center (Safe Zone editor)
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    function handleMapClick(e) {
      if (editable && onDraftCenterChange) {
        onDraftCenterChange(e.latlng.lat, e.latlng.lng)
      }
    }

    map.on('click', handleMapClick)
    return () => {
      map.off('click', handleMapClick)
    }
  }, [editable, onDraftCenterChange])

  // 3. Render Patient Markers in place (no remount flicker) + Spiderfy offset
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    const currentMarkers = markersRef.current
    const activePatientIds = new Set()
    const bounds = []

    // Filter patients with valid coordinates
    const patientsWithLoc = patients.filter(
      (p) =>
        p.latest_location &&
        typeof p.latest_location.latitude === 'number' &&
        typeof p.latest_location.longitude === 'number'
    )

    // Group patients sharing exact/near-identical coordinates to apply radial spiderfy offset
    const coordGroups = new Map()
    patientsWithLoc.forEach((patient) => {
      const lat = patient.latest_location.latitude
      const lng = patient.latest_location.longitude
      const key = `${lat.toFixed(5)},${lng.toFixed(5)}`
      if (!coordGroups.has(key)) coordGroups.set(key, [])
      coordGroups.get(key).push(patient)
    })

    const computedPositions = {}
    coordGroups.forEach((group) => {
      if (group.length === 1) {
        const p = group[0]
        computedPositions[p.id] = [p.latest_location.latitude, p.latest_location.longitude]
      } else {
        // Deterministic radial offset (~18m circle with 45deg rotation)
        const offsetRadius = 0.00016
        group.forEach((p, index) => {
          const angle = (2 * Math.PI * index) / group.length + Math.PI / 4
          const lat = p.latest_location.latitude
          const lng = p.latest_location.longitude
          const radLat = (lat * Math.PI) / 180
          const adjLat = lat + offsetRadius * Math.sin(angle)
          const adjLng = lng + (offsetRadius * Math.cos(angle)) / Math.max(0.1, Math.cos(radLat))
          computedPositions[p.id] = [adjLat, adjLng]
        })
      }
    })

    patientsWithLoc.forEach((patient) => {
      const loc = patient.latest_location
      const id = patient.id
      activePatientIds.add(id)
      const latLng = computedPositions[id] || [loc.latitude, loc.longitude]
      bounds.push([loc.latitude, loc.longitude])

      const isStale = patient.tracking_status === 'STALE'
      const isOutside = patient.geofence_status === 'OUTSIDE'
      const isHighRisk = patient.risk_level === 'HIGH'
      const isSelected = id === selectedPatientId

      let color = 'emerald'
      let pulse = false

      if (isStale) {
        color = 'slate' // Grey for stale markers
        pulse = false
      } else if (isOutside || isHighRisk) {
        color = 'red'
        pulse = true
      } else if (isSelected) {
        color = 'emerald'
        pulse = true
      }

      const icon = createColoredIcon(color, pulse)

      // Format last seen text
      let lastSeenText = 'Last seen: not live'
      if (patient.last_seen_at) {
        if (isStale) {
          const diffMin = Math.max(
            1,
            Math.round((Date.now() - new Date(patient.last_seen_at).getTime()) / 60000)
          )
          lastSeenText = `Last seen ${diffMin} min ago (not live)`
        } else {
          lastSeenText = `Last seen: ${formatRelativeTime(patient.last_seen_at)} (${formatLocalTime(patient.last_seen_at)})`
        }
      }

      // Battery status text with colored level (>=50% emerald, 20-49% amber, <20% rose)
      let batteryHtml = ''
      if (typeof patient.battery_level === 'number') {
        const pct = Math.round(patient.battery_level <= 1 ? patient.battery_level * 100 : patient.battery_level)
        const batColor = pct >= 50 ? '#10b981' : pct >= 20 ? '#f59e0b' : '#ef4444'
        const chargingTag = patient.is_charging
          ? ' <span style="color:#0d9488; font-weight:700;">(⚡ Charging)</span>'
          : ''
        batteryHtml = `<div style="color: ${batColor}; font-weight: 600;">Battery: ${pct}%${chargingTag}</div>`
      }

      // Geofence text
      const geofenceText = patient.geofence_status || 'UNKNOWN'
      const geofenceColor =
        geofenceText === 'INSIDE'
          ? '#10b981'
          : geofenceText === 'OUTSIDE'
          ? '#ef4444'
          : '#64748b'

      const statusBadgeColor = isStale ? '#94a3b8' : isOutside ? '#ef4444' : '#10b981'
      const statusTitle = isStale ? 'STALE' : isOutside ? 'OUTSIDE SAFE ZONE' : 'ACTIVE'

      const popupContent = `
        <div style="font-family: inherit; font-size: 13px; min-width: 180px; padding: 2px;">
          <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px;">
            <strong style="font-size: 14px; color: #0f172a;">${patient.name || 'Patient'}</strong>
            <span style="font-size: 10px; font-weight: 800; padding: 2px 6px; border-radius: 6px; background: ${statusBadgeColor}20; color: ${statusBadgeColor}; text-transform: uppercase;">
              ${statusTitle}
            </span>
          </div>
          <div style="margin-top: 6px; font-size: 11px; display: flex; flex-direction: column; gap: 3px; color: #475569;">
            <div>Geofence: <span style="font-weight: 700; color: ${geofenceColor};">${geofenceText}</span></div>
            ${batteryHtml}
            ${(() => {
              const transportMode = patient.latest_location?.transport_mode || patient.transport_mode
              if (!transportMode) return ''
              const spd = typeof patient.latest_location?.speed === 'number' ? Math.round(patient.latest_location.speed * 3.6) : null
              const spdText = spd !== null ? ` (${spd} km/h)` : ''
              return `<div style="color: #6366f1; font-weight: 600;">Mode: ${transportMode.replace(/_/g, ' ')}${spdText}</div>`
            })()}
            <div style="color: ${isStale ? '#94a3b8' : '#64748b'}; font-size: 10.5px;">${lastSeenText}</div>
            ${loc.accuracy ? `<div style="font-size: 10px; color: #94a3b8;">Accuracy: &plusmn;${Math.round(loc.accuracy)}m</div>` : ''}
          </div>
          <div style="margin-top: 8px; font-size: 10.5px; color: #0d9488; font-weight: 600;">
            Click pin to select patient
          </div>
        </div>
      `

      if (currentMarkers[id]) {
        currentMarkers[id].setLatLng(latLng)
        currentMarkers[id].setIcon(icon)
        currentMarkers[id].setPopupContent(popupContent)
      } else {
        const marker = L.marker(latLng, { icon, title: patient.name })
        marker.bindPopup(popupContent)
        marker.on('click', () => {
          if (onSelectPatient) onSelectPatient(id)
        })
        marker.addTo(map)
        currentMarkers[id] = marker
      }
    })

    // Remove obsolete markers
    Object.keys(currentMarkers).forEach((id) => {
      if (!activePatientIds.has(id)) {
        currentMarkers[id].remove()
        delete currentMarkers[id]
      }
    })

    // Fit bounds on first load and when patient set changes (not on every periodic poll)
    const patientIdsKey = patientsWithLoc
      .map((p) => p.id)
      .sort()
      .join(',')
    if (bounds.length > 0) {
      if (!initialFitDoneRef.current || prevPatientIdsKeyRef.current !== patientIdsKey) {
        if (bounds.length === 1) {
          map.setView(bounds[0], zoom)
        } else {
          map.fitBounds(L.latLngBounds(bounds), { padding: [50, 50], maxZoom: 16 })
        }
        initialFitDoneRef.current = true
        prevPatientIdsKeyRef.current = patientIdsKey
      }
    }
  }, [patients, selectedPatientId, onSelectPatient, zoom])

  // 4. Focus on selected patient when changed
  useEffect(() => {
    const map = mapRef.current
    if (!map || !selectedPatientId) return

    const selectedPatient = patients.find((p) => p.id === selectedPatientId)
    if (selectedPatient?.latest_location) {
      const { latitude, longitude } = selectedPatient.latest_location
      if (typeof latitude === 'number' && typeof longitude === 'number') {
        map.panTo([latitude, longitude], { animate: true })
      }
    }
  }, [selectedPatientId, patients])

  // 5. Draw Safe Zones Circles
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    circlesRef.current.forEach((c) => c.remove())
    circlesRef.current = []

    const activePatient = patients.find((p) => p.id === selectedPatientId) || patients[0]
    const anyOutside = activePatient?.geofence_status === 'OUTSIDE'
    const anyApproaching = Boolean(activePatient?.approaching_boundary)
    const zoneColor = anyOutside ? '#dc2626' : anyApproaching ? '#d97706' : '#0d9488'
    const zoneFill = anyOutside ? '#ef4444' : anyApproaching ? '#f59e0b' : '#14b8a6'

    safeZones.forEach((zone) => {
      if (typeof zone.latitude === 'number' && typeof zone.longitude === 'number' && zone.radius_meters) {
        const circle = L.circle([zone.latitude, zone.longitude], {
          radius: zone.radius_meters,
          color: zoneColor,
          fillColor: zoneFill,
          fillOpacity: anyOutside ? 0.18 : 0.15,
          weight: anyOutside ? 2.5 : 2,
        }).bindTooltip(zone.name || 'Safe Zone', { permanent: false, direction: 'top' })

        circle.addTo(map)
        circlesRef.current.push(circle)
      }
    })
  }, [safeZones, patients, selectedPatientId])

  // 6. Draw Trail / Breadcrumb polyline color-coded by transport mode
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    trailPolylinesRef.current.forEach((poly) => {
      try {
        poly.remove()
      } catch (err) {
        console.debug('Trail polyline cleanup skipped:', err?.message)
      }
    })
    trailPolylinesRef.current = []

    if (trailLocations && trailLocations.length > 1) {
      const validPoints = trailLocations.filter(
        (l) => typeof l.latitude === 'number' && typeof l.longitude === 'number'
      )

      for (let i = 0; i < validPoints.length - 1; i++) {
        const p1 = validPoints[i]
        const p2 = validPoints[i + 1]
        const mode = p2.transport_mode || p1.transport_mode || 'WALKING'
        const color = getTransportModeColor(mode)
        const speedKmh = typeof p2.speed === 'number' ? Math.round(p2.speed * 3.6) : null

        const segment = L.polyline(
          [
            [p1.latitude, p1.longitude],
            [p2.latitude, p2.longitude],
          ],
          {
            color,
            weight: 4,
            opacity: 0.85,
          }
        )

        if (typeof segment.bindTooltip === 'function') {
          segment.bindTooltip(
            `${mode.replace(/_/g, ' ')}${speedKmh !== null ? ` (${speedKmh} km/h)` : ''}`,
            { sticky: true }
          )
        }

        segment.addTo(map)
        trailPolylinesRef.current.push(segment)
      }
    }
  }, [trailLocations])

  // 7. Draft Safe Zone Marker + Circle (creation / editing)
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    if (draftMarkerRef.current) {
      draftMarkerRef.current.remove()
      draftMarkerRef.current = null
    }
    if (draftCircleRef.current) {
      draftCircleRef.current.remove()
      draftCircleRef.current = null
    }

    if (draftCenter && typeof draftCenter.latitude === 'number' && typeof draftCenter.longitude === 'number') {
      const draftPos = [draftCenter.latitude, draftCenter.longitude]

      const marker = L.marker(draftPos, {
        draggable: editable,
        icon: createColoredIcon('blue', false),
      }).addTo(map)

      if (editable) {
        marker.on('dragend', (e) => {
          const latlng = e.target.getLatLng()
          if (onDraftCenterChange) {
            onDraftCenterChange(latlng.lat, latlng.lng)
          }
        })
      }
      draftMarkerRef.current = marker

      if (draftRadiusMeters && draftRadiusMeters > 0) {
        const circle = L.circle(draftPos, {
          radius: draftRadiusMeters,
          color: '#2563eb',
          fillColor: '#3b82f6',
          fillOpacity: 0.2,
          weight: 2,
          dashArray: '4, 4',
        }).addTo(map)
        draftCircleRef.current = circle
      }

      // Fly to draft if initial setup
      if (editable && !patients.length) {
        map.setView(draftPos, zoom)
      }
    }
  }, [draftCenter, draftRadiusMeters, editable, onDraftCenterChange, zoom, patients.length])

  // 8. Caregiver "You are here" marker
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    if (caregiverMarkerRef.current) {
      caregiverMarkerRef.current.remove()
      caregiverMarkerRef.current = null
    }

    if (showCaregiverLocation && caregiverPos) {
      const pos = [caregiverPos.latitude, caregiverPos.longitude]
      const marker = L.marker(pos, {
        icon: createCaregiverIcon(),
        title: 'You are here (Caregiver)',
      }).bindPopup('<strong>You are here</strong><div style="font-size:11px;color:#64748b;">Caregiver device location</div>')
      marker.addTo(map)
      caregiverMarkerRef.current = marker
    }
  }, [showCaregiverLocation, caregiverPos])

  // Caregiver location toggle handler
  const handleToggleCaregiverLocation = useCallback(async () => {
    if (showCaregiverLocation) {
      setShowCaregiverLocation(false)
      setLocatingError('')
      return
    }

    try {
      setLocatingError('')
      const pos = await getCurrentLocation()
      setCaregiverPos(pos)
      setShowCaregiverLocation(true)
      if (mapRef.current) {
        mapRef.current.panTo([pos.latitude, pos.longitude], { animate: true })
      }
    } catch (err) {
      setLocatingError(err.message || 'Could not access device location.')
    }
  }, [showCaregiverLocation])

  // Helper to re-center on all patients
  const handleFitAll = () => {
    const map = mapRef.current
    if (!map) return
    const bounds = []
    patients.forEach((p) => {
      if (p.latest_location?.latitude && p.latest_location?.longitude) {
        bounds.push([p.latest_location.latitude, p.latest_location.longitude])
      }
    })
    if (showCaregiverLocation && caregiverPos) {
      bounds.push([caregiverPos.latitude, caregiverPos.longitude])
    }
    if (bounds.length > 0) {
      map.fitBounds(L.latLngBounds(bounds), { padding: [50, 50], maxZoom: 16 })
    }
  }

  const hasAnyLocation = patients.some(
    (p) => p.latest_location && typeof p.latest_location.latitude === 'number'
  )

  const patientsWithoutLocation = patients.filter(
    (p) =>
      !p.latest_location ||
      typeof p.latest_location.latitude !== 'number' ||
      typeof p.latest_location.longitude !== 'number'
  )

  return (
    <div
      style={{
        position: 'relative',
        zIndex: 0,
        isolation: 'isolate',
        overflow: 'hidden',
        width: '100%',
      }}
      className="rounded-2xl border border-slate-200 shadow-sm bg-slate-100"
    >
      <div
        ref={containerRef}
        data-testid="live-map-container"
        style={{ width: '100%', height }}
        className="z-0"
      />

      {/* Floating map controls (strictly inside map container's local stacking context) */}
      {showControls && (
        <div className="absolute top-3 right-3 z-20 flex flex-col items-end gap-2 pointer-events-auto">
          <div className="flex items-center gap-2">
            {/* Live indicator badge */}
            <div className="px-2.5 py-1 text-[11px] font-semibold bg-white/95 text-slate-700 rounded-lg shadow-md border border-slate-200/80 backdrop-blur-sm flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
              <span>LIVE</span>
              {lastUpdatedTimestamp && (
                <span className="text-slate-400 font-normal">({secondsAgo}s ago)</span>
              )}
            </div>

            {/* Toggle My Location */}
            <button
              type="button"
              onClick={handleToggleCaregiverLocation}
              className={`px-2.5 py-1 text-[11px] font-semibold rounded-lg shadow-md border transition-all flex items-center gap-1.5 backdrop-blur-sm cursor-pointer ${
                showCaregiverLocation
                  ? 'bg-blue-600 text-white border-blue-600'
                  : 'bg-white/95 text-slate-700 hover:text-blue-600 border-slate-200/80 hover:bg-white'
              }`}
              title="Show my current location on map"
            >
              <Compass className="w-3.5 h-3.5" />
              <span>{showCaregiverLocation ? 'My Location On' : 'Show My Location'}</span>
            </button>

            {/* Fit All Patients */}
            {hasAnyLocation && (
              <button
                type="button"
                onClick={handleFitAll}
                className="px-2.5 py-1 text-[11px] font-semibold bg-white/95 hover:bg-white text-slate-700 hover:text-teal-700 rounded-lg shadow-md border border-slate-200/80 transition-all flex items-center gap-1.5 backdrop-blur-sm cursor-pointer"
                title="Fit all patient locations in view"
              >
                <span>Fit All</span>
              </button>
            )}
          </div>

          {locatingError && (
            <div className="px-3 py-1.5 text-[11px] bg-rose-50 border border-rose-200 text-rose-700 rounded-lg shadow-sm max-w-xs">
              {locatingError}
            </div>
          )}
        </div>
      )}

      {/* Non-blocking tile error notice */}
      {tileError && (
        <div className="absolute bottom-2 left-2 z-20 px-3 py-1.5 text-[11px] bg-amber-50 border border-amber-200 text-amber-800 rounded-lg shadow-sm flex items-center gap-1.5">
          <AlertCircle className="w-3.5 h-3.5 text-amber-600" />
          <span>Tiles taking longer to load. Retrying...</span>
        </div>
      )}

      {/* Empty state overlay card (kept strictly INSIDE map container z-10) */}
      {!hasAnyLocation && !draftCenter && (
        <div className="absolute inset-0 z-10 pointer-events-none flex items-center justify-center p-4 bg-slate-900/10 backdrop-blur-[1px]">
          <div className="bg-white/95 backdrop-blur-md px-5 py-4 rounded-xl shadow-lg border border-slate-200 text-center max-w-sm pointer-events-auto">
            <div className="w-10 h-10 rounded-full bg-teal-50 text-teal-600 flex items-center justify-center mx-auto mb-2 text-lg font-bold">
              📍
            </div>
            <h4 className="text-sm font-bold text-slate-800">No Location Reported Yet</h4>
            <p className="text-xs text-slate-500 mt-1">
              Patients will appear on this live map as soon as their devices report GPS coordinates.
            </p>
          </div>
        </div>
      )}

      {/* Floating trip trail legend when trail points exist */}
      {trailLocations && trailLocations.length > 1 && (
        <div
          data-testid="trip-trail-legend"
          className="absolute bottom-3 left-3 z-[1000] bg-white/95 backdrop-blur-xs px-3 py-1.5 rounded-xl border border-slate-200/80 shadow-md flex items-center gap-2.5 text-[10px] font-bold text-slate-700 pointer-events-auto"
        >
          <span className="text-slate-400 uppercase tracking-wider text-[9px]">Trail:</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-emerald-500" /> Walk</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-amber-500" /> Bike</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-purple-500" /> Car/Bus</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-rose-500" /> Train</span>
        </div>
      )}

      {/* Patients without location chip row */}
      {patientsWithoutLocation.length > 0 && (
        <div
          data-testid="no-location-patients"
          className="px-4 py-2.5 bg-slate-50 border-t border-slate-200/80 flex flex-wrap items-center gap-2"
        >
          <div className="flex items-center gap-1.5 text-slate-500 text-xs font-semibold">
            <MapPinOff className="w-3.5 h-3.5 text-slate-400" />
            <span>No location yet:</span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {patientsWithoutLocation.map((p) => {
              const isSelected = p.id === selectedPatientId
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => onSelectPatient && onSelectPatient(p.id)}
                  className={`px-2.5 py-1 text-xs font-semibold rounded-lg border transition-all cursor-pointer flex items-center gap-1.5 ${
                    isSelected
                      ? 'bg-teal-50 border-teal-500 text-teal-800 ring-1 ring-teal-500/30 font-bold'
                      : 'bg-white hover:bg-slate-100 border-slate-200 text-slate-600'
                  }`}
                  title={`Select ${p.name} (no GPS coordinates yet)`}
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-slate-300"></span>
                  <span>{p.name}</span>
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
