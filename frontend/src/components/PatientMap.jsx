import { useEffect, useRef, useState } from 'react'
import { importLibrary, setOptions } from '@googlemaps/js-api-loader'

// A close-in default suitable for viewing one person's immediate
// surroundings: tight enough to be useful, loose enough that normal
// GPS jitter doesn't read as large movement. Documented in
// docs/google-maps-integration.md; not derived from any specific
// geography.
const DEFAULT_ZOOM = 16

// Module-level (not per-component) so the Maps JS API script is only
// ever requested once for the whole page, no matter how many times a
// PatientMap instance mounts/unmounts (e.g. every time the caregiver
// switches patients — see CaregiverTrackingPage's key-based remount).
// Loading the script more than once causes Google's own loader to
// warn/error.
let googleMapsOptionsSet = false
let mapsLibraryPromise = null

// Test-only escape hatch: resets the module-level cache above so each
// test can exercise loading from a clean state without fighting
// vi.resetModules()'s interaction with the mocked loader. Never
// called from application code.
export function __resetMapsLibraryCacheForTests() {
  googleMapsOptionsSet = false
  mapsLibraryPromise = null
}

function loadMapsLibrary(apiKey) {
  if (!googleMapsOptionsSet) {
    setOptions({ key: apiKey, v: 'weekly' })
    googleMapsOptionsSet = true
  }
  if (!mapsLibraryPromise) {
    mapsLibraryPromise = importLibrary('maps')
  }
  return mapsLibraryPromise
}

/**
 * Visualizes the latest known coordinates for one patient, that
 * patient's active safe zones (read-only circles), and — while a
 * safe zone is being created/edited — one additional editable
 * marker + circle for the zone currently being drafted.
 *
 * Purely a visualization layer: it never determines a location
 * itself (no navigator.geolocation here), never decides
 * inside/outside (that's the backend Haversine calculation — see
 * docs/geofencing-safe-zones.md), and never talks to FastAPI itself —
 * the caller (CaregiverTrackingPage) fetches everything from the
 * existing APIs and passes it down as props.
 */
export default function PatientMap({
  apiKey,
  latitude,
  longitude,
  markerTitle = 'Patient location',
  safeZones = [],
  draftCenter = null,
  draftRadiusMeters = null,
  editable = false,
  onDraftCenterChange,
}) {
  const containerRef = useRef(null)
  const mapRef = useRef(null)
  const markerRef = useRef(null)
  const hasCenteredRef = useRef(false)
  const safeZoneCirclesRef = useRef([])
  const draftMarkerRef = useRef(null)
  const draftCircleRef = useRef(null)
  const clickListenerRef = useRef(null)

  const [loadState, setLoadState] = useState('idle') // idle | loading | loaded | error

  const hasPatientCoordinates = typeof latitude === 'number' && typeof longitude === 'number'
  const firstSafeZoneWithCoordinates = safeZones.find(
    (zone) => typeof zone.latitude === 'number' && typeof zone.longitude === 'number',
  )
  // The map needs *something* to center on the first time it's
  // created. Prefer the patient's own location; if that doesn't exist
  // yet, an existing safe zone's center is a reasonable fallback (a
  // caregiver may configure zones before the patient ever reports a
  // location). Never a hard-coded/fake coordinate — if neither
  // exists, no map is created at all (see the render logic below).
  const initialCenter = hasPatientCoordinates
    ? { lat: latitude, lng: longitude }
    : firstSafeZoneWithCoordinates
      ? { lat: firstSafeZoneWithCoordinates.latitude, lng: firstSafeZoneWithCoordinates.longitude }
      : null
  const hasMapContent = initialCenter !== null

  // Create the map itself, once, as soon as there is something to
  // center it on.
  useEffect(() => {
    if (!apiKey || !hasMapContent || mapRef.current) return undefined
    let cancelled = false
    setLoadState('loading')

    loadMapsLibrary(apiKey)
      .then(({ Map }) => {
        if (cancelled || !containerRef.current || mapRef.current) return
        mapRef.current = new Map(containerRef.current, {
          center: initialCenter,
          zoom: DEFAULT_ZOOM,
          // Kept deliberately minimal — no drawing tools, place
          // search, traffic/transit layers, or street view here (see
          // docs/google-maps-integration.md).
          streetViewControl: false,
          mapTypeControl: false,
          fullscreenControl: true,
          zoomControl: true,
        })
        hasCenteredRef.current = true
        setLoadState('loaded')
      })
      .catch(() => {
        if (!cancelled) setLoadState('error')
      })

    return () => {
      cancelled = true
    }
    // Deliberately only keyed on apiKey/hasMapContent: this effect's
    // job is solely "create the map once". Coordinate changes on an
    // already-created map are handled by the effects below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiKey, hasMapContent])

  // Patient marker: move (or create once) whenever coordinates
  // change, without ever recreating the map or forcing a recenter
  // after the first fix — this is what lets a caregiver pan/zoom
  // freely and not have the map fight them on every poll tick.
  useEffect(() => {
    if (loadState !== 'loaded' || !mapRef.current || !hasPatientCoordinates) return

    const position = { lat: latitude, lng: longitude }

    if (!markerRef.current) {
      markerRef.current = new window.google.maps.Marker({
        position,
        map: mapRef.current,
        title: markerTitle,
      })
    } else {
      markerRef.current.setPosition(position)
    }

    if (!hasCenteredRef.current) {
      mapRef.current.setCenter(position)
      hasCenteredRef.current = true
    }
  }, [latitude, longitude, loadState, hasPatientCoordinates, markerTitle])

  // Saved safe zones: read-only circles. Safe zones change far less
  // often than a poll tick (only on actual create/edit/deactivate —
  // see docs/geofencing-safe-zones.md), so simply clearing and
  // recreating all of them whenever the list changes is simple and
  // cheap — never a per-poll-tick cost.
  useEffect(() => {
    if (loadState !== 'loaded' || !mapRef.current || !window.google?.maps) return

    safeZoneCirclesRef.current.forEach((circle) => circle.setMap(null))
    safeZoneCirclesRef.current = safeZones
      .filter((zone) => typeof zone.latitude === 'number' && typeof zone.longitude === 'number')
      .map(
        (zone) =>
          new window.google.maps.Circle({
            map: mapRef.current,
            center: { lat: zone.latitude, lng: zone.longitude },
            radius: zone.radiusMeters,
            strokeColor: '#4285F4',
            strokeOpacity: 0.8,
            strokeWeight: 2,
            fillColor: '#4285F4',
            fillOpacity: 0.15,
            clickable: false,
          }),
      )
  }, [safeZones, loadState])

  // The zone currently being created/edited: one editable marker +
  // circle, updated in place (never recreated) as the caregiver types
  // coordinates/radius or drags the marker.
  useEffect(() => {
    if (loadState !== 'loaded' || !mapRef.current || !window.google?.maps) return

    if (!draftCenter) {
      if (draftMarkerRef.current) {
        draftMarkerRef.current.setMap(null)
        draftMarkerRef.current = null
      }
      if (draftCircleRef.current) {
        draftCircleRef.current.setMap(null)
        draftCircleRef.current = null
      }
      return
    }

    const position = { lat: draftCenter.latitude, lng: draftCenter.longitude }
    const radius = draftRadiusMeters ?? 100

    if (!draftMarkerRef.current) {
      draftMarkerRef.current = new window.google.maps.Marker({
        position,
        map: mapRef.current,
        draggable: editable,
        title: 'Safe zone center (unsaved)',
      })
      draftMarkerRef.current.addListener('dragend', (event) => {
        onDraftCenterChange?.(event.latLng.lat(), event.latLng.lng())
      })
    } else {
      draftMarkerRef.current.setPosition(position)
      draftMarkerRef.current.setDraggable(editable)
    }

    if (!draftCircleRef.current) {
      draftCircleRef.current = new window.google.maps.Circle({
        map: mapRef.current,
        center: position,
        radius,
        strokeColor: '#EA4335',
        strokeOpacity: 0.9,
        strokeWeight: 2,
        fillColor: '#EA4335',
        fillOpacity: 0.15,
        clickable: false,
      })
    } else {
      draftCircleRef.current.setCenter(position)
      draftCircleRef.current.setRadius(radius)
    }
  }, [draftCenter, draftRadiusMeters, editable, loadState, onDraftCenterChange])

  // While editable, clicking anywhere on the map also moves the
  // draft marker there (in addition to dragging it directly) — a
  // simple map-based center-selection mechanism that needs no
  // Places/Geocoding API (see docs/geofencing-safe-zones.md).
  useEffect(() => {
    if (loadState !== 'loaded' || !mapRef.current) return undefined

    if (clickListenerRef.current) {
      clickListenerRef.current.remove()
      clickListenerRef.current = null
    }

    if (!editable) return undefined

    clickListenerRef.current = mapRef.current.addListener('click', (event) => {
      onDraftCenterChange?.(event.latLng.lat(), event.latLng.lng())
    })

    return () => {
      if (clickListenerRef.current) {
        clickListenerRef.current.remove()
        clickListenerRef.current = null
      }
    }
  }, [editable, loadState, onDraftCenterChange])

  // Cleanup on unmount only (e.g. the caregiver switches patients,
  // which remounts this component under a new `key`): detach every
  // marker/circle and release references. The Maps JS API has no
  // formal "destroy" call for a Map instance; this is the standard,
  // honest extent of cleanup it supports.
  useEffect(() => {
    return () => {
      if (markerRef.current) {
        markerRef.current.setMap(null)
        markerRef.current = null
      }
      safeZoneCirclesRef.current.forEach((circle) => circle.setMap(null))
      safeZoneCirclesRef.current = []
      if (draftMarkerRef.current) {
        draftMarkerRef.current.setMap(null)
        draftMarkerRef.current = null
      }
      if (draftCircleRef.current) {
        draftCircleRef.current.setMap(null)
        draftCircleRef.current = null
      }
      if (clickListenerRef.current) {
        clickListenerRef.current.remove()
        clickListenerRef.current = null
      }
      mapRef.current = null
    }
  }, [])

  if (!apiKey) {
    return <p data-testid="map-status">Google Maps is not configured.</p>
  }

  if (!hasMapContent) {
    return <p data-testid="map-status">No location data available yet.</p>
  }

  return (
    <div>
      {loadState === 'error' && <p data-testid="map-status">Could not load Google Maps.</p>}
      {loadState === 'loading' && <p data-testid="map-status">Loading map...</p>}
      <div
        ref={containerRef}
        data-testid="map-container"
        className="patient-map"
        role="region"
        aria-label="Patient location map"
        style={{
          width: '100%',
          height: '320px',
          display: loadState === 'loaded' ? 'block' : 'none',
        }}
      />
    </div>
  )
}
