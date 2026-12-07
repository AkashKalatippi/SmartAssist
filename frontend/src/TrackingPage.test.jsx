import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import TrackingPage from './TrackingPage'

function mockGeolocationSuccess(position) {
  const watchPosition = vi.fn((success) => {
    success(position)
    return 1
  })
  const clearWatch = vi.fn()
  vi.stubGlobal('navigator', {
    ...navigator,
    geolocation: { watchPosition, clearWatch },
  })
  return { watchPosition, clearWatch }
}

function mockGeolocationError(error) {
  const watchPosition = vi.fn((_success, failure) => {
    failure(error)
    return 1
  })
  const clearWatch = vi.fn()
  vi.stubGlobal('navigator', {
    ...navigator,
    geolocation: { watchPosition, clearWatch },
  })
  return { watchPosition, clearWatch }
}

const GEOLOCATION_ERROR_CODES = { PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 }

beforeEach(() => {
  window.history.replaceState({}, '', '/')
  sessionStorage.clear()
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('TrackingPage', () => {
  it('prompts for a manual tracking code when none is provided', () => {
    render(<TrackingPage />)
    expect(screen.getByLabelText(/tracking code/i)).toBeInTheDocument()
  })

  it('reads the tracking token from the URL and hides it from the address bar', () => {
    window.history.replaceState({}, '', '/?token=abc123')
    render(<TrackingPage />)
    expect(screen.queryByLabelText(/tracking code/i)).not.toBeInTheDocument()
    expect(window.location.search).toBe('')
  })

  it('accepts a manually entered tracking code', () => {
    render(<TrackingPage />)
    fireEvent.change(screen.getByLabelText(/tracking code/i), { target: { value: 'manual-token' } })
    fireEvent.click(screen.getByRole('button', { name: /save code/i }))
    expect(screen.queryByLabelText(/tracking code/i)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /start tracking/i })).toBeInTheDocument()
  })

  it('shows an error status when location permission is denied', async () => {
    window.history.replaceState({}, '', '/?token=abc123')
    mockGeolocationError({ code: 1, ...GEOLOCATION_ERROR_CODES })
    render(<TrackingPage />)

    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }))

    await waitFor(() => {
      expect(screen.getByTestId('tracking-message')).toHaveTextContent(/permission was denied/i)
    })
  })

  it('shows an offline status when location is unavailable', async () => {
    window.history.replaceState({}, '', '/?token=abc123')
    mockGeolocationError({ code: 2, ...GEOLOCATION_ERROR_CODES })
    render(<TrackingPage />)

    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }))

    await waitFor(() => {
      expect(screen.getByTestId('tracking-status')).toHaveTextContent('offline')
    })
  })

  it('submits a captured location to the backend and shows active status', async () => {
    window.history.replaceState({}, '', '/?token=abc123')
    const position = {
      coords: {
        latitude: 12.34,
        longitude: 56.78,
        accuracy: 10,
        altitude: null,
        speed: null,
        heading: null,
      },
      timestamp: Date.now(),
    }
    mockGeolocationSuccess(position)

    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: 'recorded' }) })
    vi.stubGlobal('fetch', fetchMock)

    render(<TrackingPage />)
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }))

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1)
    })

    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toContain('/api/tracking/location')
    const body = JSON.parse(options.body)
    expect(body.tracking_token).toBe('abc123')
    expect(body.latitude).toBe(12.34)
    expect(body.longitude).toBe(56.78)
    expect(body).not.toHaveProperty('patient_id')

    await waitFor(() => {
      expect(screen.getByTestId('tracking-status')).toHaveTextContent('active')
    })
  })

  it('shows an offline status when the backend request fails outright', async () => {
    window.history.replaceState({}, '', '/?token=abc123')
    const position = {
      coords: { latitude: 1, longitude: 2, accuracy: 5, altitude: null, speed: null, heading: null },
      timestamp: Date.now(),
    }
    mockGeolocationSuccess(position)
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network down')))

    render(<TrackingPage />)
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }))

    await waitFor(() => {
      expect(screen.getByTestId('tracking-status')).toHaveTextContent('offline')
    })
  })

  it('shows an error status when the backend rejects the submission', async () => {
    window.history.replaceState({}, '', '/?token=abc123')
    const position = {
      coords: { latitude: 1, longitude: 2, accuracy: 5, altitude: null, speed: null, heading: null },
      timestamp: Date.now(),
    }
    mockGeolocationSuccess(position)
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401 }))

    render(<TrackingPage />)
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }))

    await waitFor(() => {
      expect(screen.getByTestId('tracking-message')).toHaveTextContent(/rejected/i)
    })
  })
})
