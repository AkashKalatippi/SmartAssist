import { useEffect, useRef, useState, useCallback } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import {
  Search,
  MapPin,
  Compass,
  Loader2,
  X,
  AlertCircle,
  Sliders,
} from 'lucide-react'
import {
  DEFAULT_TILE_URL,
  DEFAULT_ATTRIBUTION,
  DEFAULT_COUNTRY_CODES,
  searchAddress,
  reverseGeocode,
  getCurrentLocation,
} from '../lib/mapConfig'

// Vite asset bundler icon setup
import iconRetinaUrl from 'leaflet/dist/images/marker-icon-2x.png'
import iconUrl from 'leaflet/dist/images/marker-icon.png'
import shadowUrl from 'leaflet/dist/images/marker-shadow.png'

if (L.Icon?.Default?.prototype) {
  delete L.Icon.Default.prototype._getIconUrl
  L.Icon.Default.mergeOptions({
    iconRetinaUrl,
    iconUrl,
    shadowUrl,
  })
}

function createPickerPinIcon() {
  return L.divIcon({
    className: 'location-picker-pin',
    html: `
      <div style="position: relative; width: 36px; height: 36px; display: flex; align-items: center; justify-content: center; cursor: grab;">
        <div style="position: absolute; width: 32px; height: 32px; border-radius: 9999px; background: rgba(13, 148, 136, 0.25); animation: ping 2s cubic-bezier(0, 0, 0.2, 1) infinite;"></div>
        <div style="width: 26px; height: 26px; border-radius: 9999px; background: #0d9488; border: 3px solid white; box-shadow: 0 4px 10px rgba(0,0,0,0.35); display: flex; align-items: center; justify-content: center;">
          <div style="width: 8px; height: 8px; border-radius: 9999px; background: white;"></div>
        </div>
      </div>
    `,
    iconSize: [36, 36],
    iconAnchor: [18, 18],
    popupAnchor: [0, -18],
  })
}

/**
 * Reusable LocationPicker component.
 * Features:
 * - OpenStreetMap / Leaflet map with draggable pin
 * - Click map to position pin; drag pin to fine tune
 * - Reverse geocode on drag end (rate limited, fallback to coords on error)
 * - Nominatim search (debounced >=500ms, <=1 req/s, AbortController, max 6 results)
 * - "Use my current location" button with clear geolocation error handling
 * - Radius slider + number input with live circle preview (clamped to backend min/max)
 * - Safe z-index isolation and invalidateSize on mount/modal open
 */
export default function LocationPicker({
  latitude = 12.9716,
  longitude = 77.5946,
  radiusMeters = 300,
  address = '',
  onChange,
  showRadius = true,
  minRadius = 10,
  maxRadius = 50000,
  countryCodes = DEFAULT_COUNTRY_CODES,
  height = '320px',
  disabled = false,
  label = 'Location & Safe Zone Boundary',
}) {
  const containerRef = useRef(null)
  const mapRef = useRef(null)
  const markerRef = useRef(null)
  const circleRef = useRef(null)

  // Search state
  const [searchQuery, setSearchQuery] = useState('')
  const [isSearching, setIsSearching] = useState(false)
  const [searchResults, setSearchResults] = useState([])
  const [searchError, setSearchError] = useState('')
  const [isDropdownOpen, setIsDropdownOpen] = useState(false)
  const searchAbortRef = useRef(null)
  const searchDebounceRef = useRef(null)

  // Geolocation & Reverse Geocode state
  const [isLocating, setIsLocating] = useState(false)
  const [geoError, setGeoError] = useState('')
  const [resolvedAddress, setResolvedAddress] = useState(address || '')
  const [isReverseGeocoding, setIsReverseGeocoding] = useState(false)
  const reverseAbortRef = useRef(null)
  const lastReverseTimeRef = useRef(0)

  // Keep internal address in sync with prop if changed from outside
  useEffect(() => {
    if (address && address !== resolvedAddress) {
      setResolvedAddress(address)
    }
  }, [address])

  // Reverse geocoding helper (rate-limited <=1 req/s, abort controller)
  const performReverseGeocode = useCallback(
    async (lat, lon) => {
      if (reverseAbortRef.current) {
        reverseAbortRef.current.abort()
      }
      const controller = new AbortController()
      reverseAbortRef.current = controller

      // Rate limit: ensure at least 1000ms between calls
      const now = Date.now()
      const timeSinceLast = now - lastReverseTimeRef.current
      if (timeSinceLast < 1000) {
        await new Promise((resolve) => setTimeout(resolve, 1000 - timeSinceLast))
      }
      lastReverseTimeRef.current = Date.now()

      setIsReverseGeocoding(true)
      try {
        const placeName = await reverseGeocode(lat, lon, controller.signal)
        if (!controller.signal.aborted) {
          setResolvedAddress(placeName)
          onChange?.({
            latitude: lat,
            longitude: lon,
            radiusMeters,
            address: placeName,
          })
        }
      } catch {
        // Fallback: keep lat/lng coordinates without erroring
        const fallback = `${lat.toFixed(5)}, ${lon.toFixed(5)}`
        setResolvedAddress(fallback)
        onChange?.({
          latitude: lat,
          longitude: lon,
          radiusMeters,
          address: fallback,
        })
      } finally {
        setIsReverseGeocoding(false)
      }
    },
    [radiusMeters, onChange],
  )

  // 1. Initialize Map
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const initialLat = typeof latitude === 'number' && !isNaN(latitude) ? latitude : 12.9716
    const initialLng = typeof longitude === 'number' && !isNaN(longitude) ? longitude : 77.5946

    const map = L.map(containerRef.current, {
      center: [initialLat, initialLng],
      zoom: 15,
      zoomControl: true,
      attributionControl: true,
      tap: false,
      touchZoom: true,
    })

    const tileLayer = L.tileLayer(DEFAULT_TILE_URL, {
      attribution: DEFAULT_ATTRIBUTION,
      maxZoom: 19,
    })
    tileLayer.addTo(map)

    // Pin marker
    const marker = L.marker([initialLat, initialLng], {
      draggable: !disabled,
      icon: createPickerPinIcon(),
      title: 'Drag to adjust location',
    }).addTo(map)

    // Drag end listener
    marker.on('dragend', (e) => {
      const pos = e.target.getLatLng()
      if (circleRef.current) {
        circleRef.current.setLatLng(pos)
      }
      performReverseGeocode(pos.lat, pos.lng)
    })

    // Click map to reposition pin
    map.on('click', (e) => {
      if (disabled) return
      const { lat, lng } = e.latlng
      marker.setLatLng([lat, lng])
      if (circleRef.current) {
        circleRef.current.setLatLng([lat, lng])
      }
      performReverseGeocode(lat, lng)
    })

    // Optional safe zone circle
    if (showRadius && radiusMeters) {
      const circle = L.circle([initialLat, initialLng], {
        radius: radiusMeters,
        color: '#0d9488',
        weight: 2,
        fillColor: '#14b8a6',
        fillOpacity: 0.18,
      }).addTo(map)
      circleRef.current = circle
    }

    mapRef.current = map
    markerRef.current = marker

    // Invalidate size on initial open & modal transitions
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
      if (searchAbortRef.current) searchAbortRef.current.abort()
      if (reverseAbortRef.current) reverseAbortRef.current.abort()
      map.remove()
      mapRef.current = null
      markerRef.current = null
      circleRef.current = null
    }
  }, []) // initialize once on mount

  // 2. React to prop updates (latitude, longitude, radiusMeters)
  useEffect(() => {
    if (!mapRef.current || !markerRef.current) return
    const lat = typeof latitude === 'number' && !isNaN(latitude) ? latitude : 12.9716
    const lng = typeof longitude === 'number' && !isNaN(longitude) ? longitude : 77.5946

    const currentPos = markerRef.current.getLatLng()
    if (
      Math.abs(currentPos.lat - lat) > 0.00001 ||
      Math.abs(currentPos.lng - lng) > 0.00001
    ) {
      markerRef.current.setLatLng([lat, lng])
      if (circleRef.current) {
        circleRef.current.setLatLng([lat, lng])
      }
    }
  }, [latitude, longitude])

  useEffect(() => {
    if (!circleRef.current) return
    if (typeof radiusMeters === 'number' && !isNaN(radiusMeters)) {
      circleRef.current.setRadius(radiusMeters)
    }
  }, [radiusMeters])

  // 3. Search query change (debounced >=500ms, AbortController)
  const handleSearchInputChange = (e) => {
    const val = e.target.value
    setSearchQuery(val)
    setSearchError('')

    if (searchDebounceRef.current) {
      clearTimeout(searchDebounceRef.current)
    }
    if (searchAbortRef.current) {
      searchAbortRef.current.abort()
    }

    if (!val.trim()) {
      setSearchResults([])
      setIsDropdownOpen(false)
      setIsSearching(false)
      return
    }

    setIsSearching(true)
    searchDebounceRef.current = setTimeout(async () => {
      const controller = new AbortController()
      searchAbortRef.current = controller

      try {
        const results = await searchAddress(val, controller.signal, countryCodes)
        if (!controller.signal.aborted) {
          setSearchResults(results)
          setIsDropdownOpen(results.length > 0)
          if (results.length === 0) {
            setSearchError('No matching places found.')
          }
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setSearchResults([])
          setSearchError('Could not reach search service. Try clicking on the map.')
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsSearching(false)
        }
      }
    }, 500)
  }

  // 4. Select candidate from Nominatim search dropdown
  const handleSelectSearchResult = (candidate) => {
    const lat = parseFloat(candidate.lat)
    const lon = parseFloat(candidate.lon)
    if (isNaN(lat) || isNaN(lon)) return

    setIsDropdownOpen(false)
    setSearchResults([])
    setSearchQuery('')
    setSearchError('')
    setResolvedAddress(candidate.display_name)

    // Center map and move pin
    if (mapRef.current) {
      mapRef.current.flyTo([lat, lon], 16)
    }
    if (markerRef.current) {
      markerRef.current.setLatLng([lat, lon])
    }
    if (circleRef.current) {
      circleRef.current.setLatLng([lat, lon])
    }

    onChange?.({
      latitude: lat,
      longitude: lon,
      radiusMeters,
      address: candidate.display_name,
    })
  }

  // 5. "Use my current location"
  const handleUseCurrentLocation = async () => {
    setIsLocating(true)
    setGeoError('')
    try {
      const pos = await getCurrentLocation()
      const { latitude: lat, longitude: lon } = pos

      if (mapRef.current) {
        mapRef.current.flyTo([lat, lon], 16)
      }
      if (markerRef.current) {
        markerRef.current.setLatLng([lat, lon])
      }
      if (circleRef.current) {
        circleRef.current.setLatLng([lat, lon])
      }

      await performReverseGeocode(lat, lon)
    } catch (err) {
      setGeoError(err.message || 'Unable to retrieve your current location.')
    } finally {
      setIsLocating(false)
    }
  }

  // 6. Radius slider & number input change (clamped to [minRadius, maxRadius])
  const handleRadiusChange = (val) => {
    const num = Number(val)
    if (isNaN(num)) return
    const clamped = Math.max(minRadius, Math.min(maxRadius, num))
    if (circleRef.current) {
      circleRef.current.setRadius(clamped)
    }
    onChange?.({
      latitude,
      longitude,
      radiusMeters: clamped,
      address: resolvedAddress,
    })
  }

  return (
    <div className="space-y-3 font-sans" data-testid="location-picker">
      {/* Label and Current Location trigger */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="text-xs font-bold text-slate-800 flex items-center gap-1.5 m-0">
          <MapPin className="w-4 h-4 text-teal-600 shrink-0" />
          <span>{label}</span>
        </label>

        <button
          type="button"
          data-testid="use-my-location-btn"
          onClick={handleUseCurrentLocation}
          disabled={disabled || isLocating}
          className="text-xs font-bold text-teal-700 hover:text-teal-800 bg-teal-50 hover:bg-teal-100/80 px-2.5 py-1 rounded-lg border border-teal-200 transition-colors flex items-center gap-1 cursor-pointer disabled:opacity-50"
        >
          {isLocating ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin text-teal-600" />
          ) : (
            <Compass className="w-3.5 h-3.5 text-teal-600" />
          )}
          <span>{isLocating ? 'Locating...' : 'Use my current location'}</span>
        </button>
      </div>

      {/* Geolocation error message */}
      {geoError && (
        <div
          role="alert"
          data-testid="location-picker-geo-error"
          className="p-2.5 bg-rose-50 border border-rose-200 rounded-xl text-xs text-rose-700 flex items-center gap-2"
        >
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
          <span>{geoError}</span>
        </div>
      )}

      {/* Search box with autocomplete dropdown */}
      <div className="relative">
        <div className="relative flex items-center">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 pointer-events-none" />
          <input
            type="text"
            data-testid="location-search-input"
            value={searchQuery}
            onChange={handleSearchInputChange}
            placeholder="Search address or landmark to center pin..."
            disabled={disabled}
            className="w-full pl-9 pr-9 py-2 rounded-xl border border-slate-200 bg-white text-xs outline-none focus:border-teal-500 font-medium text-slate-800 placeholder:text-slate-400 shadow-sm transition-all"
          />
          {searchQuery && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => {
                setSearchQuery('')
                setSearchResults([])
                setIsDropdownOpen(false)
              }}
              className="absolute right-2.5 p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
          {isSearching && (
            <Loader2 className="w-3.5 h-3.5 animate-spin text-teal-600 absolute right-2.5 pointer-events-none" />
          )}
        </div>

        {/* Search Results Dropdown */}
        {isDropdownOpen && searchResults.length > 0 && (
          <div
            data-testid="location-search-results"
            className="absolute z-50 left-0 right-0 mt-1 bg-white border border-slate-200 rounded-2xl shadow-xl overflow-hidden max-h-56 overflow-y-auto divide-y divide-slate-100"
          >
            {searchResults.map((item, idx) => (
              <button
                key={idx}
                type="button"
                data-testid={`search-result-item-${idx}`}
                onClick={() => handleSelectSearchResult(item)}
                className="w-full text-left px-3.5 py-2.5 hover:bg-teal-50/80 transition-colors text-xs text-slate-800 flex items-start gap-2 cursor-pointer"
              >
                <MapPin className="w-3.5 h-3.5 text-teal-600 shrink-0 mt-0.5" />
                <span className="line-clamp-2 leading-relaxed">{item.display_name}</span>
              </button>
            ))}
          </div>
        )}

        {searchError && (
          <div className="mt-1 text-[11px] text-amber-700 bg-amber-50 p-2 rounded-lg border border-amber-200">
            {searchError}
          </div>
        )}
      </div>

      {/* Map Canvas with Isolation & InvalidateSize */}
      <div className="relative rounded-2xl overflow-hidden border border-slate-200 shadow-sm isolate z-0">
        <div
          ref={containerRef}
          data-testid="location-picker-map"
          style={{ height }}
          className="w-full z-0 cursor-crosshair"
        />

        {/* Reverse geocoding loading pill */}
        {isReverseGeocoding && (
          <div className="absolute top-2.5 right-2.5 z-20 bg-white/95 backdrop-blur-sm border border-slate-200 shadow-md px-2.5 py-1 rounded-full text-[11px] font-semibold text-slate-700 flex items-center gap-1.5 animate-pulse">
            <Loader2 className="w-3 h-3 animate-spin text-teal-600" />
            <span>Resolving address...</span>
          </div>
        )}

        {/* Tip overlay */}
        <div className="absolute bottom-2 left-2 z-10 bg-slate-900/80 backdrop-blur-xs text-white text-[10px] px-2.5 py-1 rounded-lg pointer-events-none shadow-sm">
          Click map or drag pin to position
        </div>
      </div>

      {/* Address & Coordinates Display */}
      <div className="bg-slate-50 border border-slate-200/80 rounded-xl p-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 max-w-full">
          <MapPin className="w-3.5 h-3.5 text-teal-600 shrink-0" />
          <span
            data-testid="location-picker-address"
            className="font-medium text-slate-700 truncate max-w-xs sm:max-w-md"
            title={resolvedAddress || 'Coordinates selected'}
          >
            {resolvedAddress || 'No address resolved yet (drag pin to pick)'}
          </span>
        </div>
        <div
          data-testid="location-picker-coords"
          className="font-mono text-[11px] text-slate-500 font-semibold bg-white px-2 py-0.5 rounded-md border border-slate-200"
        >
          {Number(latitude).toFixed(5)}, {Number(longitude).toFixed(5)}
        </div>
      </div>

      {/* Radius Controls (Live Slider + Number Input) */}
      {showRadius && (
        <div className="bg-white border border-slate-200 rounded-2xl p-3.5 space-y-2.5 shadow-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              <Sliders className="w-3.5 h-3.5 text-teal-600" />
              <span className="text-xs font-bold text-slate-800">
                Safe Zone Radius
              </span>
            </div>
            <div className="flex items-center gap-1 text-xs">
              <input
                type="number"
                data-testid="radius-number-input"
                min={minRadius}
                max={maxRadius}
                value={radiusMeters ?? ''}
                onChange={(e) => handleRadiusChange(e.target.value)}
                disabled={disabled}
                className="w-20 px-2 py-1 rounded-lg border border-slate-200 text-right font-bold text-slate-900 text-xs outline-none focus:border-teal-500"
              />
              <span className="text-slate-500 font-semibold">meters</span>
            </div>
          </div>

          <div className="space-y-1">
            <input
              type="range"
              data-testid="radius-slider-input"
              min={minRadius}
              max={maxRadius}
              step={10}
              value={radiusMeters ?? minRadius}
              onChange={(e) => handleRadiusChange(e.target.value)}
              disabled={disabled}
              className="w-full accent-teal-600 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] text-slate-400 font-medium">
              <span>Min: {minRadius}m</span>
              <span>Default: 300m</span>
              <span>Max: {maxRadius.toLocaleString()}m</span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
