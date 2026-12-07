import { render, screen, fireEvent } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import LiveMap from './LiveMap'

// Mock Leaflet
class FakeMap {
  constructor(container, options) {
    this.container = container
    this.center = options.center
    this.zoom = options.zoom
    this._listeners = {}
    this.fitBoundsCalls = []
    FakeMap.instances.push(this)
  }

  on(event, handler) {
    this._listeners[event] = handler
    return this
  }

  off(event) {
    delete this._listeners[event]
    return this
  }

  setView(latLng, zoom) {
    this.center = latLng
    this.zoom = zoom
    return this
  }

  panTo(latLng) {
    this.center = latLng
    return this
  }

  fitBounds(bounds, options) {
    this.fitBoundsCalls.push({ bounds, options })
    return this
  }

  invalidateSize() {
    return this
  }

  remove() {
    const idx = FakeMap.instances.indexOf(this)
    if (idx !== -1) FakeMap.instances.splice(idx, 1)
  }
}
FakeMap.instances = []

class FakeMarker {
  constructor(latLng, options) {
    this.latLng = Array.isArray(latLng) ? { lat: latLng[0], lng: latLng[1] } : latLng
    this.options = options
    this._listeners = {}
    this.popupContent = ''
    this.icon = options?.icon
    FakeMarker.instances.push(this)
  }

  addTo(map) {
    this.map = map
    return this
  }

  getLatLng() {
    return this.latLng
  }

  setLatLng(latLng) {
    this.latLng = Array.isArray(latLng) ? { lat: latLng[0], lng: latLng[1] } : latLng
    return this
  }

  setIcon(icon) {
    this.icon = icon
    return this
  }

  bindPopup(content) {
    this.popupContent = content
    return this
  }

  setPopupContent(content) {
    this.popupContent = content
    return this
  }

  on(event, handler) {
    this._listeners[event] = handler
    return this
  }

  remove() {
    const idx = FakeMarker.instances.indexOf(this)
    if (idx !== -1) FakeMarker.instances.splice(idx, 1)
  }

  _triggerClick() {
    this._listeners.click?.()
  }
}
FakeMarker.instances = []

class FakeCircle {
  constructor(latLng, options) {
    this.latLng = Array.isArray(latLng) ? { lat: latLng[0], lng: latLng[1] } : latLng
    this.radius = options.radius
    FakeCircle.instances.push(this)
  }

  addTo(map) {
    this.map = map
    return this
  }

  bindTooltip() {
    return this
  }

  remove() {
    const idx = FakeCircle.instances.indexOf(this)
    if (idx !== -1) FakeCircle.instances.splice(idx, 1)
  }
}
FakeCircle.instances = []

class FakePolyline {
  constructor(latLngs, options) {
    this.latLngs = latLngs
    this.options = options
    FakePolyline.instances.push(this)
  }

  addTo(map) {
    this.map = map
    return this
  }

  bindTooltip() {
    return this
  }

  remove() {
    const idx = FakePolyline.instances.indexOf(this)
    if (idx !== -1) FakePolyline.instances.splice(idx, 1)
  }
}
FakePolyline.instances = []

vi.mock('leaflet', () => {
  return {
    default: {
      map: (container, options) => new FakeMap(container, options),
      tileLayer: () => ({
        on: vi.fn(),
        addTo: vi.fn(),
      }),
      marker: (latLng, options) => new FakeMarker(latLng, options),
      circle: (latLng, options) => new FakeCircle(latLng, options),
      polyline: (latLngs, options) => new FakePolyline(latLngs, options),
      latLngBounds: (bounds) => ({ bounds }),
      divIcon: (opts) => ({ ...opts, _isDivIcon: true }),
      Icon: {
        Default: {
          prototype: {},
          mergeOptions: vi.fn(),
        },
      },
    },
  }
})

describe('LiveMap component', () => {
  beforeEach(() => {
    FakeMap.instances = []
    FakeMarker.instances = []
    FakeCircle.instances = []
    FakePolyline.instances = []
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('renders markers for all patients with valid coordinates', () => {
    const patients = [
      {
        id: 'p-1',
        name: 'Alice Cooper',
        latest_location: { latitude: 12.9716, longitude: 77.5946, accuracy: 10 },
        tracking_status: 'ACTIVE',
        geofence_status: 'INSIDE',
      },
      {
        id: 'p-2',
        name: 'Bob Dylan',
        latest_location: { latitude: 12.98, longitude: 77.6 },
        tracking_status: 'ACTIVE',
        geofence_status: 'OUTSIDE',
      },
    ]

    render(<LiveMap patients={patients} selectedPatientId="p-1" />)

    // Two patient markers created
    expect(FakeMarker.instances.length).toBe(2)
    expect(FakeMarker.instances[0].options.title).toBe('Alice Cooper')
    expect(FakeMarker.instances[1].options.title).toBe('Bob Dylan')
  })

  it('renders "No location yet" chip row for patients without coordinates and allows selection', () => {
    const onSelect = vi.fn()
    const patients = [
      {
        id: 'p-1',
        name: 'Alice Cooper',
        latest_location: { latitude: 12.9716, longitude: 77.5946 },
        tracking_status: 'ACTIVE',
      },
      {
        id: 'p-2',
        name: 'Charlie Brown',
        latest_location: null,
      },
      {
        id: 'p-3',
        name: 'David Bowie',
        latest_location: undefined,
      },
    ]

    render(<LiveMap patients={patients} selectedPatientId="p-1" onSelectPatient={onSelect} />)

    const noLocContainer = screen.getByTestId('no-location-patients')
    expect(noLocContainer).toBeInTheDocument()
    expect(screen.getByText('No location yet:')).toBeInTheDocument()

    const charlieBtn = screen.getByTitle('Select Charlie Brown (no GPS coordinates yet)')
    expect(charlieBtn).toBeInTheDocument()
    fireEvent.click(charlieBtn)
    expect(onSelect).toHaveBeenCalledWith('p-2')
  })

  it('applies radial spiderfy offset when patients share identical coordinates', () => {
    const patients = [
      {
        id: 'p-1',
        name: 'Patient One',
        latest_location: { latitude: 12.9716, longitude: 77.5946 },
      },
      {
        id: 'p-2',
        name: 'Patient Two',
        latest_location: { latitude: 12.9716, longitude: 77.5946 }, // Exact same coords
      },
    ]

    render(<LiveMap patients={patients} />)

    expect(FakeMarker.instances.length).toBe(2)
    const m1 = FakeMarker.instances[0]
    const m2 = FakeMarker.instances[1]

    // Verify coordinates are offset and not identical
    expect(m1.latLng.lat).not.toBe(m2.latLng.lat)
    expect(m1.latLng.lng).not.toBe(m2.latLng.lng)
  })

  it('renders STALE marker with slate styling and "not live" text in popup', () => {
    const pastTime = new Date(Date.now() - 15 * 60000).toISOString() // 15 mins ago
    const patients = [
      {
        id: 'p-stale',
        name: 'Stale Patient',
        latest_location: { latitude: 12.9716, longitude: 77.5946 },
        tracking_status: 'STALE',
        last_seen_at: pastTime,
        battery_level: 42,
        is_charging: false,
      },
    ]

    render(<LiveMap patients={patients} />)

    expect(FakeMarker.instances.length).toBe(1)
    const marker = FakeMarker.instances[0]
    expect(marker.popupContent).toContain('STALE')
    expect(marker.popupContent).toContain('15 min ago (not live)')
    expect(marker.popupContent).toContain('Battery: 42%')
  })

  it('clicking a marker triggers onSelectPatient callback', () => {
    const onSelect = vi.fn()
    const patients = [
      {
        id: 'p-1',
        name: 'Alice Cooper',
        latest_location: { latitude: 12.9716, longitude: 77.5946 },
      },
    ]

    render(<LiveMap patients={patients} onSelectPatient={onSelect} />)

    expect(FakeMarker.instances.length).toBe(1)
    FakeMarker.instances[0]._triggerClick()
    expect(onSelect).toHaveBeenCalledWith('p-1')
  })

  it('"Fit All" button fits bounds across all patients with coordinates', () => {
    const patients = [
      {
        id: 'p-1',
        name: 'Alice',
        latest_location: { latitude: 12.9716, longitude: 77.5946 },
      },
      {
        id: 'p-2',
        name: 'Bob',
        latest_location: { latitude: 13.0, longitude: 77.65 },
      },
    ]

    render(<LiveMap patients={patients} />)

    const mapInstance = FakeMap.instances[0]
    const fitAllButton = screen.getByTitle('Fit all patient locations in view')
    expect(fitAllButton).toBeInTheDocument()

    const initialFitCalls = mapInstance.fitBoundsCalls.length
    fireEvent.click(fitAllButton)
    expect(mapInstance.fitBoundsCalls.length).toBe(initialFitCalls + 1)
  })

  it('renders color-coded trip trail segments and legend based on transport mode (T12)', () => {
    const trailLocations = [
      { id: 'loc-1', latitude: 12.971, longitude: 77.594, transport_mode: 'WALKING', speed: 1.2 },
      { id: 'loc-2', latitude: 12.972, longitude: 77.594, transport_mode: 'BIKE_OR_TWO_WHEELER', speed: 5.5 },
      { id: 'loc-3', latitude: 12.974, longitude: 77.594, transport_mode: 'CAR_OR_BUS', speed: 12.0 },
    ]

    render(<LiveMap patients={[]} trailLocations={trailLocations} />)

    expect(FakePolyline.instances.length).toBe(2)
    expect(FakePolyline.instances[0].options.color).toBe('#f59e0b')
    expect(FakePolyline.instances[1].options.color).toBe('#8b5cf6')

    expect(screen.getByTestId('trip-trail-legend')).toBeInTheDocument()
    expect(screen.getByText('Walk')).toBeInTheDocument()
    expect(screen.getByText('Car/Bus')).toBeInTheDocument()
  })
})
