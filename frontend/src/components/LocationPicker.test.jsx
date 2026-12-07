import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import LocationPicker from './LocationPicker'
import * as mapConfig from '../lib/mapConfig'

// Mock Leaflet
class FakeMap {
  constructor(container, options) {
    this.container = container
    this.center = options.center
    this.zoom = options.zoom
    this._listeners = {}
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

  flyTo(latLng, zoom) {
    this.center = latLng
    this.zoom = zoom
  }

  setView(latLng, zoom) {
    this.center = latLng
    this.zoom = zoom
  }

  invalidateSize() {
    return this
  }

  remove() {
    const idx = FakeMap.instances.indexOf(this)
    if (idx !== -1) FakeMap.instances.splice(idx, 1)
  }

  _triggerClick(lat, lng) {
    this._listeners.click?.({ latlng: { lat, lng } })
  }
}
FakeMap.instances = []

class FakeMarker {
  constructor(latLng, options) {
    this.latLng = { lat: latLng[0], lng: latLng[1] }
    this.options = options
    this._listeners = {}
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
    if (Array.isArray(latLng)) {
      this.latLng = { lat: latLng[0], lng: latLng[1] }
    } else {
      this.latLng = latLng
    }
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

  _triggerDragEnd(lat, lng) {
    this.latLng = { lat, lng }
    this._listeners.dragend?.({ target: this })
  }
}
FakeMarker.instances = []

class FakeCircle {
  constructor(latLng, options) {
    this.latLng = { lat: latLng[0], lng: latLng[1] }
    this.radius = options.radius
    FakeCircle.instances.push(this)
  }

  addTo(map) {
    this.map = map
    return this
  }

  setLatLng(latLng) {
    this.latLng = Array.isArray(latLng) ? { lat: latLng[0], lng: latLng[1] } : latLng
    return this
  }

  setRadius(r) {
    this.radius = r
    return this
  }

  remove() {
    const idx = FakeCircle.instances.indexOf(this)
    if (idx !== -1) FakeCircle.instances.splice(idx, 1)
  }
}
FakeCircle.instances = []

class FakeTileLayer {
  addTo(map) {
    this.map = map
    return this
  }
}

vi.mock('leaflet', () => ({
  default: {
    map: (container, options) => new FakeMap(container, options),
    marker: (latLng, options) => new FakeMarker(latLng, options),
    circle: (latLng, options) => new FakeCircle(latLng, options),
    tileLayer: () => new FakeTileLayer(),
    divIcon: (opts) => opts,
    Icon: {
      Default: {
        prototype: { _getIconUrl: vi.fn() },
        mergeOptions: vi.fn(),
      },
    },
  },
}))

describe('LocationPicker', () => {
  beforeEach(() => {
    FakeMap.instances = []
    FakeMarker.instances = []
    FakeCircle.instances = []
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('renders location picker with coordinates, address, and radius controls', () => {
    render(
      <LocationPicker
        latitude={12.9716}
        longitude={77.5946}
        radiusMeters={300}
        address="Bangalore City Center"
      />,
    )

    expect(screen.getByTestId('location-picker')).toBeInTheDocument()
    expect(screen.getByTestId('location-picker-coords')).toHaveTextContent('12.97160, 77.59460')
    expect(screen.getByTestId('location-picker-address')).toHaveTextContent('Bangalore City Center')
    expect(screen.getByTestId('radius-number-input')).toHaveValue(300)
    expect(screen.getByTestId('radius-slider-input')).toHaveValue('300')
    expect(FakeMap.instances).toHaveLength(1)
    expect(FakeMarker.instances).toHaveLength(1)
    expect(FakeCircle.instances).toHaveLength(1)
  })

  it('performs debounced Nominatim search and handles candidate selection', async () => {
    const mockResults = [
      {
        lat: '13.0827',
        lon: '80.2707',
        display_name: 'Chennai Central, Tamil Nadu, India',
      },
    ]
    const searchSpy = vi.spyOn(mapConfig, 'searchAddress').mockResolvedValue(mockResults)
    const onChange = vi.fn()

    render(
      <LocationPicker
        latitude={12.9716}
        longitude={77.5946}
        onChange={onChange}
      />,
    )

    const input = screen.getByTestId('location-search-input')
    fireEvent.change(input, { target: { value: 'Chennai' } })

    await waitFor(() => {
      expect(searchSpy).toHaveBeenCalledWith('Chennai', expect.any(AbortSignal), expect.any(String))
    })

    await waitFor(() => {
      expect(screen.getByTestId('location-search-results')).toBeInTheDocument()
      expect(screen.getByTestId('search-result-item-0')).toHaveTextContent(/Chennai Central/)
    })

    // Click candidate
    fireEvent.click(screen.getByTestId('search-result-item-0'))

    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({
        latitude: 13.0827,
        longitude: 80.2707,
        address: 'Chennai Central, Tamil Nadu, India',
      }),
    )

    expect(screen.getByTestId('location-picker-address')).toHaveTextContent('Chennai Central, Tamil Nadu, India')
    expect(FakeMap.instances[0].center).toEqual([13.0827, 80.2707])
  })

  it('updates coordinates on marker drag end and performs reverse geocoding', async () => {
    const reverseSpy = vi
      .spyOn(mapConfig, 'reverseGeocode')
      .mockResolvedValue('MG Road, Bangalore, India')
    const onChange = vi.fn()

    render(
      <LocationPicker
        latitude={12.9716}
        longitude={77.5946}
        onChange={onChange}
      />,
    )

    expect(FakeMarker.instances).toHaveLength(1)
    const marker = FakeMarker.instances[0]

    // Simulate drag end to new coords
    marker._triggerDragEnd(12.975, 77.6)

    await waitFor(() => {
      expect(reverseSpy).toHaveBeenCalledWith(12.975, 77.6, expect.any(AbortSignal))
    })

    await waitFor(() => {
      expect(onChange).toHaveBeenCalledWith(
        expect.objectContaining({
          latitude: 12.975,
          longitude: 77.6,
          address: 'MG Road, Bangalore, India',
        }),
      )
    })
  })

  it('retains lat/lng and provides coordinate fallback when reverse geocoding fails', async () => {
    vi.spyOn(mapConfig, 'reverseGeocode').mockRejectedValue(new Error('Network error'))
    const onChange = vi.fn()

    render(
      <LocationPicker
        latitude={12.9716}
        longitude={77.5946}
        onChange={onChange}
      />,
    )

    const marker = FakeMarker.instances[0]
    marker._triggerDragEnd(12.5, 77.5)

    await waitFor(() => {
      expect(onChange).toHaveBeenCalledWith(
        expect.objectContaining({
          latitude: 12.5,
          longitude: 77.5,
          address: '12.50000, 77.50000',
        }),
      )
    })

    expect(screen.getByTestId('location-picker-address')).toHaveTextContent('12.50000, 77.50000')
  })

  it('displays user-facing error message when geolocation permission is denied', async () => {
    vi.spyOn(mapConfig, 'getCurrentLocation').mockRejectedValue(
      new Error('Location permission was denied. Please allow location access in your browser settings.'),
    )

    render(<LocationPicker latitude={12.9716} longitude={77.5946} />)

    const btn = screen.getByTestId('use-my-location-btn')
    fireEvent.click(btn)

    await waitFor(() => {
      expect(screen.getByTestId('location-picker-geo-error')).toHaveTextContent(/Location permission was denied/i)
    })
  })

  it('enforces backend min (10m) and max (50000m) bounds via clamping', () => {
    const onChange = vi.fn()
    render(
      <LocationPicker
        latitude={12.9716}
        longitude={77.5946}
        radiusMeters={300}
        minRadius={10}
        maxRadius={50000}
        onChange={onChange}
      />,
    )

    const numberInput = screen.getByTestId('radius-number-input')

    // Below min
    fireEvent.change(numberInput, { target: { value: '5' } })
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        radiusMeters: 10,
      }),
    )

    // Above max
    fireEvent.change(numberInput, { target: { value: '60000' } })
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        radiusMeters: 50000,
      }),
    )

    // Valid value
    fireEvent.change(numberInput, { target: { value: '500' } })
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        radiusMeters: 500,
      }),
    )
  })
})
