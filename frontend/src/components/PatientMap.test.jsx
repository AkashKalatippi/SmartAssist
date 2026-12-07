import { render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { importLibrary, setOptions } from '@googlemaps/js-api-loader'
import PatientMap, { __resetMapsLibraryCacheForTests } from './PatientMap'

vi.mock('@googlemaps/js-api-loader', () => ({
  setOptions: vi.fn(),
  importLibrary: vi.fn(),
}))

class FakeMap {
  constructor(container, options) {
    this.container = container
    this.center = options.center
    this.zoom = options.zoom
    this.options = options
    this._listeners = {}
    FakeMap.instances.push(this)
  }

  setCenter(position) {
    this.center = position
  }

  setZoom(zoom) {
    this.zoom = zoom
  }

  addListener(event, handler) {
    this._listeners[event] = handler
    return { remove: vi.fn() }
  }

  _triggerClick(lat, lng) {
    this._listeners.click?.({ latLng: { lat: () => lat, lng: () => lng } })
  }
}
FakeMap.instances = []

class FakeMarker {
  constructor(options) {
    this.position = options.position
    this.map = options.map
    this.title = options.title
    this.draggable = options.draggable
    this._listeners = {}
    FakeMarker.instances.push(this)
  }

  setPosition(position) {
    this.position = position
  }

  setMap(map) {
    this.map = map
  }

  setDraggable(draggable) {
    this.draggable = draggable
  }

  addListener(event, handler) {
    this._listeners[event] = handler
    return { remove: vi.fn() }
  }

  _triggerDragEnd(lat, lng) {
    this._listeners.dragend?.({ latLng: { lat: () => lat, lng: () => lng } })
  }
}
FakeMarker.instances = []

class FakeCircle {
  constructor(options) {
    this.center = options.center
    this.radius = options.radius
    this.map = options.map
    FakeCircle.instances.push(this)
  }

  setCenter(center) {
    this.center = center
  }

  setRadius(radius) {
    this.radius = radius
  }

  setMap(map) {
    this.map = map
  }
}
FakeCircle.instances = []

beforeEach(() => {
  __resetMapsLibraryCacheForTests()
  FakeMap.instances = []
  FakeMarker.instances = []
  FakeCircle.instances = []
  window.google = { maps: { Marker: FakeMarker, Circle: FakeCircle } }
  importLibrary.mockReset()
  importLibrary.mockResolvedValue({ Map: FakeMap })
  setOptions.mockClear()
})

afterEach(() => {
  vi.restoreAllMocks()
  delete window.google
})

describe('PatientMap', () => {
  it('shows a configuration message when no API key is provided', () => {
    render(<PatientMap apiKey="" latitude={1} longitude={2} />)
    expect(screen.getByTestId('map-status')).toHaveTextContent(/not configured/i)
    expect(importLibrary).not.toHaveBeenCalled()
  })

  it('shows a no-location message and creates no marker when coordinates are missing', () => {
    render(<PatientMap apiKey="fake-key" latitude={null} longitude={null} />)
    expect(screen.getByTestId('map-status')).toHaveTextContent(/no location data/i)
    expect(FakeMarker.instances).toHaveLength(0)
  })

  it('centers the map on the first valid location and creates exactly one marker', async () => {
    render(<PatientMap apiKey="fake-key" latitude={12.34} longitude={56.78} />)

    await waitFor(() => expect(FakeMap.instances).toHaveLength(1))
    expect(FakeMap.instances[0].center).toEqual({ lat: 12.34, lng: 56.78 })

    await waitFor(() => expect(FakeMarker.instances).toHaveLength(1))
    expect(FakeMarker.instances[0].position).toEqual({ lat: 12.34, lng: 56.78 })
    expect(FakeMarker.instances[0].title).toBe('Patient location')
  })

  it('moves the existing marker on a coordinate update instead of creating a new one', async () => {
    const { rerender } = render(<PatientMap apiKey="fake-key" latitude={1} longitude={1} />)

    await waitFor(() => expect(FakeMarker.instances).toHaveLength(1))
    const marker = FakeMarker.instances[0]

    rerender(<PatientMap apiKey="fake-key" latitude={2} longitude={2} />)

    await waitFor(() => expect(marker.position).toEqual({ lat: 2, lng: 2 }))
    expect(FakeMarker.instances).toHaveLength(1) // still just the one marker — no duplicate
  })

  it('does not recenter the map on a subsequent update after the initial fix', async () => {
    const { rerender } = render(<PatientMap apiKey="fake-key" latitude={1} longitude={1} />)

    await waitFor(() => expect(FakeMap.instances).toHaveLength(1))
    const map = FakeMap.instances[0]
    expect(map.center).toEqual({ lat: 1, lng: 1 })

    rerender(<PatientMap apiKey="fake-key" latitude={9} longitude={9} />)

    await waitFor(() => expect(FakeMarker.instances[0].position).toEqual({ lat: 9, lng: 9 }))
    // Map center must still reflect the *first* fix, not the update —
    // the caregiver's own pan/zoom is never fought on every poll tick.
    expect(map.center).toEqual({ lat: 1, lng: 1 })
    expect(FakeMap.instances).toHaveLength(1) // map itself was never recreated either
  })

  it('keeps showing the last known marker for a STALE (but present) location', async () => {
    // PatientMap only ever receives coordinates — "stale" is a status
    // concept owned by CaregiverTrackingPage, not this component. This
    // confirms the marker simply stays put when coordinates stop
    // changing (simulating polling that keeps returning the same
    // last-known fix while status has flipped to STALE upstream).
    const { rerender } = render(<PatientMap apiKey="fake-key" latitude={5} longitude={5} />)
    await waitFor(() => expect(FakeMarker.instances).toHaveLength(1))
    const marker = FakeMarker.instances[0]

    rerender(<PatientMap apiKey="fake-key" latitude={5} longitude={5} />)

    expect(marker.map).not.toBeNull()
    expect(FakeMarker.instances).toHaveLength(1)
  })

  it('detaches the marker on unmount', async () => {
    const { unmount } = render(<PatientMap apiKey="fake-key" latitude={1} longitude={1} />)

    await waitFor(() => expect(FakeMarker.instances).toHaveLength(1))
    const marker = FakeMarker.instances[0]
    expect(marker.map).not.toBeNull()

    unmount()
    expect(marker.map).toBeNull()
  })

  it('shows a controlled error message when the Maps API fails to load, without leaking details', async () => {
    importLibrary.mockRejectedValueOnce(new Error('network blocked, key=fake-key'))

    render(<PatientMap apiKey="fake-key" latitude={1} longitude={1} />)

    await waitFor(() => {
      expect(screen.getByTestId('map-status')).toHaveTextContent(/could not load google maps/i)
    })
    expect(screen.queryByText(/network blocked/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/fake-key/i)).not.toBeInTheDocument()
  })

  // --- Phase 9: safe-zone circles ---

  it('renders one circle per saved safe zone', async () => {
    const zones = [
      { id: 'z1', name: 'Home', latitude: 1, longitude: 1, radiusMeters: 500 },
      { id: 'z2', name: 'School', latitude: 2, longitude: 2, radiusMeters: 300 },
    ]
    render(<PatientMap apiKey="fake-key" latitude={1} longitude={1} safeZones={zones} />)

    await waitFor(() => expect(FakeCircle.instances).toHaveLength(2))
    expect(FakeCircle.instances[0].center).toEqual({ lat: 1, lng: 1 })
    expect(FakeCircle.instances[0].radius).toBe(500)
    expect(FakeCircle.instances[1].radius).toBe(300)
  })

  it('initializes the map centered on the first safe zone when the patient has no location yet', async () => {
    const zones = [{ id: 'z1', name: 'Home', latitude: 7, longitude: 8, radiusMeters: 200 }]
    render(<PatientMap apiKey="fake-key" latitude={null} longitude={null} safeZones={zones} />)

    await waitFor(() => expect(FakeMap.instances).toHaveLength(1))
    expect(FakeMap.instances[0].center).toEqual({ lat: 7, lng: 8 })
    expect(FakeMarker.instances).toHaveLength(0) // no patient marker — no patient location exists
  })

  it('shows the no-location message when there is neither a patient location nor any safe zone', () => {
    render(<PatientMap apiKey="fake-key" latitude={null} longitude={null} safeZones={[]} />)
    expect(screen.getByTestId('map-status')).toHaveTextContent(/no location data/i)
  })

  // --- Phase 9: draft zone (create/edit) ---

  it('creates a draft marker and circle when a draft center is provided', async () => {
    render(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={250}
        editable
      />,
    )

    await waitFor(() => expect(FakeCircle.instances).toHaveLength(1))
    expect(FakeCircle.instances[0].center).toEqual({ lat: 3, lng: 4 })
    expect(FakeCircle.instances[0].radius).toBe(250)

    const draftMarker = FakeMarker.instances.find((marker) => marker.position.lat === 3)
    expect(draftMarker).toBeTruthy()
    expect(draftMarker.draggable).toBe(true)
  })

  it('updates the draft circle radius in place without creating a new circle', async () => {
    const { rerender } = render(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={250}
        editable
      />,
    )
    await waitFor(() => expect(FakeCircle.instances).toHaveLength(1))

    rerender(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={999}
        editable
      />,
    )

    await waitFor(() => expect(FakeCircle.instances[0].radius).toBe(999))
    expect(FakeCircle.instances).toHaveLength(1)
  })

  it('reports the new center when the caregiver drags the draft marker', async () => {
    const onDraftCenterChange = vi.fn()
    render(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={100}
        editable
        onDraftCenterChange={onDraftCenterChange}
      />,
    )

    await waitFor(() => expect(FakeMarker.instances.some((m) => m.position.lat === 3)).toBe(true))
    const draftMarker = FakeMarker.instances.find((marker) => marker.position.lat === 3)
    draftMarker._triggerDragEnd(9, 10)

    expect(onDraftCenterChange).toHaveBeenCalledWith(9, 10)
  })

  it('reports the clicked location when the map is clicked while editable', async () => {
    const onDraftCenterChange = vi.fn()
    render(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={100}
        editable
        onDraftCenterChange={onDraftCenterChange}
      />,
    )

    await waitFor(() => expect(FakeMap.instances[0]?._listeners?.click).toBeDefined())
    FakeMap.instances[0]._triggerClick(11, 12)

    expect(onDraftCenterChange).toHaveBeenCalledWith(11, 12)
  })

  it('does not move the draft marker on map click when not editable', async () => {
    const onDraftCenterChange = vi.fn()
    render(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={100}
        editable={false}
        onDraftCenterChange={onDraftCenterChange}
      />,
    )

    await waitFor(() => expect(FakeCircle.instances).toHaveLength(1))
    FakeMap.instances[0]._triggerClick(11, 12)

    expect(onDraftCenterChange).not.toHaveBeenCalled()
  })

  it('removes the draft marker and circle when the draft is cleared', async () => {
    const { rerender } = render(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={100}
        editable
      />,
    )
    await waitFor(() => expect(FakeCircle.instances).toHaveLength(1))
    const draftMarker = FakeMarker.instances.find((marker) => marker.position.lat === 3)
    const draftCircle = FakeCircle.instances[0]

    rerender(<PatientMap apiKey="fake-key" latitude={1} longitude={1} draftCenter={null} editable={false} />)

    await waitFor(() => expect(draftMarker.map).toBeNull())
    expect(draftCircle.map).toBeNull()
  })

  it('cleans up safe-zone circles and the draft marker/circle on unmount', async () => {
    const zones = [{ id: 'z1', name: 'Home', latitude: 1, longitude: 1, radiusMeters: 500 }]
    const { unmount } = render(
      <PatientMap
        apiKey="fake-key"
        latitude={1}
        longitude={1}
        safeZones={zones}
        draftCenter={{ latitude: 3, longitude: 4 }}
        draftRadiusMeters={100}
        editable
      />,
    )
    await waitFor(() => expect(FakeCircle.instances).toHaveLength(2)) // one saved zone + one draft

    unmount()

    FakeCircle.instances.forEach((circle) => expect(circle.map).toBeNull())
  })
})
