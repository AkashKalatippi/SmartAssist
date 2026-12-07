import { render, screen, fireEvent, waitFor, act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import PatientHomePage from './PatientHomePage'
import * as authTokenModule from '../lib/authToken'
import * as apiModule from '../lib/api'
import { platform } from '../platform'

vi.mock('../components/LiveMap', () => ({
  default: () => <div data-testid="live-map-mock" />,
}))
vi.mock('../components/SOSButton', () => ({
  default: () => <div data-testid="sos-button-mock" />,
}))

describe('PatientHomePage Live Location & B2 Controls', () => {
  let watchCallback

  beforeEach(() => {
    vi.spyOn(authTokenModule, 'readStoredPatientToken').mockReturnValue('pt-jwt-token')
    watchCallback = null

    vi.stubGlobal('navigator', {
      ...navigator,
      geolocation: {
        watchPosition: vi.fn((cb) => {
          watchCallback = cb
          return 42
        }),
        clearWatch: vi.fn(),
        getCurrentPosition: vi.fn(),
      },
      permissions: {
        query: vi.fn().mockResolvedValue({ state: 'granted' }),
      },
    })

    vi.spyOn(platform.geolocation, 'startBackgroundTracking').mockResolvedValue({ isTracking: true })
    vi.spyOn(platform.geolocation, 'watchPosition').mockImplementation((cb) => {
      watchCallback = cb
      return 42
    })
    vi.spyOn(platform.openExternal, 'openDirections').mockResolvedValue()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('auto-starts sharing on login, shows approaching warning, Take Me Home, Call Caretaker, and confirm-to-pause', async () => {
    const apiSpy = vi.spyOn(apiModule, 'apiFetch').mockImplementation(async (endpoint, opts) => {
      if (endpoint === '/api/patient-portal/me') {
        return {
          id: 'p1',
          name: 'Arthur',
          email: 'arthur@example.com',
          safe_zones: [{ id: 'sz1', name: 'Home', latitude: 12.9716, longitude: 77.5946, radius_meters: 200 }],
          emergency_contacts: [{ id: 'ec1', contact_name: 'Jane', phone: '+919876543210' }],
          caregivers: ['Jane'],
        }
      }
      if (endpoint === '/api/patient-portal/status') {
        return {
          geofence_status: 'INSIDE',
          approaching_boundary: false,
          can_patient_pause_sharing: true,
          distance_to_zone_edge_meters: 150,
          primary_zone_name: 'Home',
          primary_zone_latitude: 12.9716,
          primary_zone_longitude: 77.5946,
          caretaker_phone: '+919876543210',
        }
      }
      if (endpoint === '/api/patient-portal/location' && opts?.method === 'POST') {
        return {
          status: 'success',
          geofence_status: 'INSIDE',
          approaching_boundary: true,
          distance_to_zone_edge_meters: 18,
          primary_zone_name: 'Home',
          primary_zone_latitude: 12.9716,
          primary_zone_longitude: 77.5946,
        }
      }
      if (endpoint === '/api/patient-portal/location/sharing-stopped') {
        return { status: 'recorded', alert_id: 'a1' }
      }
      if (endpoint.startsWith('/api/patient-portal/voice-messages')) {
        return { items: [], has_more: false, next_before_id: null, unread_count: 0 }
      }
      return []
    })

    render(
      <MemoryRouter>
        <PatientHomePage />
      </MemoryRouter>
    )

    // Auto-starts watching geolocation without manual tap
    await waitFor(() => {
      expect(platform.geolocation.watchPosition).toHaveBeenCalled()
    })

    // Emit flat coordinate observation -> POST /location merges immediate approaching_boundary snapshot
    await act(async () => {
      watchCallback({ latitude: 12.9732, longitude: 77.5946, accuracy: 8 })
    })

    await waitFor(() => {
      expect(screen.getByText(/Near Safe Area Edge/i)).toBeInTheDocument()
    })

    // Take Me Home opens directions & Call Caretaker renders tel: link
    const takeMeHome = screen.getByTestId('take-me-home-btn')
    fireEvent.click(takeMeHome)
    expect(platform.openExternal.openDirections).toHaveBeenCalledWith(12.9716, 77.5946)
    expect(screen.getByTestId('call-caretaker-btn')).toHaveAttribute('href', 'tel:+919876543210')

    // Confirm-to-stop sharing triggers SHARING_STOPPED notification endpoint
    fireEvent.click(screen.getByRole('button', { name: /Sharing Location/i }))
    expect(screen.getByText(/Pause Safety Location Sharing\?/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Pause Sharing/i }))

    await waitFor(() => {
      expect(apiSpy).toHaveBeenCalledWith(
        '/api/patient-portal/location/sharing-stopped',
        expect.objectContaining({ method: 'POST', token: 'pt-jwt-token' })
      )
    })
  })
})
