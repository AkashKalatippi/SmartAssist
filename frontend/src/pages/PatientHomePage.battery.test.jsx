import { render, screen, act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BrowserRouter } from 'react-router-dom'
import PatientHomePage from './PatientHomePage'
import * as authTokenModule from '../lib/authToken'
import * as apiModule from '../lib/api'

// Mock LiveMap and SOSButton to keep tests focused on battery telemetry
vi.mock('../components/LiveMap', () => ({
  default: () => <div data-testid="live-map-mock">Map</div>,
}))
vi.mock('../components/SOSButton', () => ({
  default: () => <div data-testid="sos-button-mock">SOS</div>,
}))

describe('PatientHomePage Battery Telemetry (T8)', () => {
  let mockBattery

  beforeEach(() => {
    vi.spyOn(authTokenModule, 'readStoredPatientToken').mockReturnValue('valid-patient-token')
    vi.spyOn(apiModule, 'apiFetch').mockImplementation(async (path) => {
      if (path === '/api/patient-portal/profile') {
        return {
          id: 'pat-1',
          name: 'Jane Doe',
          emergency_contact_phone: '+15551234567',
          safe_zones: [],
        }
      }
      if (path === '/api/patient-portal/status') {
        return {
          geofence_status: 'INSIDE',
          distance_meters: 10,
          latest_location: null,
          battery_level: 0.85,
        }
      }
      if (path === '/api/patient-portal/medications/due') {
        return []
      }
      if (path === '/api/patient-portal/medications/today') {
        return []
      }
      return {}
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
    delete navigator.getBattery
  })

  it('queries navigator.getBattery and displays level and charging status', async () => {
    const listeners = {}
    mockBattery = {
      level: 0.85,
      charging: false,
      addEventListener: vi.fn((event, cb) => {
        listeners[event] = cb
      }),
      removeEventListener: vi.fn(),
    }
    navigator.getBattery = vi.fn().mockResolvedValue(mockBattery)

    await act(async () => {
      render(
        <BrowserRouter>
          <PatientHomePage />
        </BrowserRouter>
      )
    })

    expect(screen.getByText(/85%/i)).toBeInTheDocument()

    // Test level change listener
    await act(async () => {
      mockBattery.level = 0.45
      if (listeners['levelchange']) listeners['levelchange']()
      if (mockBattery.onlevelchange) mockBattery.onlevelchange()
    })

    expect(screen.getByText(/45%/i)).toBeInTheDocument()

    // Test charging change listener
    await act(async () => {
      mockBattery.charging = true
      if (listeners['chargingchange']) listeners['chargingchange']()
      if (mockBattery.onchargingchange) mockBattery.onchargingchange()
    })

    expect(screen.getByText(/Charging/i)).toBeInTheDocument()
  })

  it('gracefully handles devices where getBattery is unavailable', async () => {
    // navigator.getBattery undefined
    delete navigator.getBattery

    await act(async () => {
      render(
        <BrowserRouter>
          <PatientHomePage />
        </BrowserRouter>
      )
    })

    expect(screen.getByText(/Battery info not available on this device/i)).toBeInTheDocument()
  })

  it('gracefully handles devices where getBattery rejects or permission denied', async () => {
    navigator.getBattery = vi.fn().mockRejectedValue(new Error('Permission denied'))

    await act(async () => {
      render(
        <BrowserRouter>
          <PatientHomePage />
        </BrowserRouter>
      )
    })

    expect(screen.getByText(/Battery info not available on this device/i)).toBeInTheDocument()
  })
})

