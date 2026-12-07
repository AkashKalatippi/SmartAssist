import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AddPatientModal from './AddPatientModal'

// Mock mapConfig
vi.mock('../lib/mapConfig', () => ({
  DEFAULT_TILE_URL: 'http://test/tiles/{z}/{x}/{y}.png',
  DEFAULT_ATTRIBUTION: 'OSM',
  DEFAULT_COUNTRY_CODES: 'in',
  searchAddress: vi.fn().mockResolvedValue([
    { lat: '12.9716', lon: '77.5946', display_name: 'Acharya Institute of Technology, Bengaluru' },
  ]),
  reverseGeocode: vi.fn().mockResolvedValue('Acharya Institute of Technology, Bengaluru'),
  getCurrentLocation: vi.fn().mockResolvedValue({ latitude: 12.9716, longitude: 77.5946, accuracy: 10 }),
}))

// Mock LiveMap and LocationPicker
vi.mock('./LiveMap', () => ({
  default: () => <div data-testid="live-map-mock">Mocked LiveMap</div>,
}))
vi.mock('./LocationPicker', () => ({
  default: ({ latitude, longitude, radiusMeters }) => (
    <div data-testid="location-picker-mock" data-lat={latitude} data-lng={longitude} data-radius={radiusMeters}>
      Mocked LocationPicker
    </div>
  ),
}))

describe('AddPatientModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders via React portal directly in document.body with higher z-index than map', () => {
    render(
      <AddPatientModal
        isOpen={true}
        onClose={vi.fn()}
        authToken="test-token"
        onPatientCreated={vi.fn()}
      />
    )

    const dialog = screen.getByRole('dialog')
    expect(dialog).toBeInTheDocument()
    expect(dialog.parentElement).toBe(document.body)
    expect(dialog.className).toContain('z-[1000]')
  })

  it('submits form against API and displays one-time patient credentials on success', async () => {
    const onPatientCreated = vi.fn()
    const onClose = vi.fn()

    const mockResponse = {
      patient: { id: 'pat-123', name: 'Ramesh Chandra' },
      email: 'ramesh@example.com',
      password: 'GeneratedPass123!',
      portal_url: '/patient/login',
      message: 'This password is shown only once.',
    }

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 201,
        json: async () => mockResponse,
      })
    )

    render(
      <AddPatientModal
        isOpen={true}
        onClose={onClose}
        authToken="test-token"
        onPatientCreated={onPatientCreated}
      />
    )

    fireEvent.change(screen.getByPlaceholderText(/e\.g\. Ramesh Chandra/i), {
      target: { value: 'Ramesh Chandra' },
    })
    fireEvent.change(screen.getByPlaceholderText(/patient@example\.com/i), {
      target: { value: 'ramesh@example.com' },
    })
    fireEvent.change(screen.getByPlaceholderText(/At least 8 characters/i), {
      target: { value: 'GeneratedPass123!' },
    })

    fireEvent.click(screen.getByRole('button', { name: /Create Patient & Setup Account/i }))

    await waitFor(() => {
      expect(screen.getByText('Patient Account Created')).toBeInTheDocument()
      expect(screen.getByText('GeneratedPass123!')).toBeInTheDocument()
      expect(screen.getByText('ramesh@example.com')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /Copy Credentials/i })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /Print/i })).toBeInTheDocument()
    })

    expect(onPatientCreated).toHaveBeenCalledWith(mockResponse.patient)
  })

  it('handles 405 Method Not Allowed error with descriptive message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 405,
        json: async () => ({ detail: 'Method Not Allowed' }),
      })
    )

    render(
      <AddPatientModal
        isOpen={true}
        onClose={vi.fn()}
        authToken="test-token"
        onPatientCreated={vi.fn()}
      />
    )

    fireEvent.change(screen.getByPlaceholderText(/e\.g\. Ramesh Chandra/i), {
      target: { value: 'Ramesh Chandra' },
    })
    fireEvent.change(screen.getByPlaceholderText(/patient@example\.com/i), {
      target: { value: 'ramesh@example.com' },
    })
    fireEvent.change(screen.getByPlaceholderText(/At least 8 characters/i), {
      target: { value: 'Password123' },
    })

    fireEvent.click(screen.getByRole('button', { name: /Create Patient & Setup Account/i }))

    await waitFor(() => {
      expect(screen.getByText(/405/i)).toBeInTheDocument()
    })
  })

  it('handles 409 duplicate email error cleanly', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        json: async () => ({ detail: 'An account with this email already exists.' }),
      })
    )

    render(
      <AddPatientModal
        isOpen={true}
        onClose={vi.fn()}
        authToken="test-token"
        onPatientCreated={vi.fn()}
      />
    )

    fireEvent.change(screen.getByPlaceholderText(/e\.g\. Ramesh Chandra/i), {
      target: { value: 'Ramesh Chandra' },
    })
    fireEvent.change(screen.getByPlaceholderText(/patient@example\.com/i), {
      target: { value: 'ramesh@example.com' },
    })
    fireEvent.change(screen.getByPlaceholderText(/At least 8 characters/i), {
      target: { value: 'Password123' },
    })

    fireEvent.click(screen.getByRole('button', { name: /Create Patient & Setup Account/i }))

    await waitFor(() => {
      expect(screen.getByText('An account with this email already exists.')).toBeInTheDocument()
    })
  })

  it('closes on Escape key press', () => {
    const onClose = vi.fn()
    render(
      <AddPatientModal
        isOpen={true}
        onClose={onClose}
        authToken="test-token"
        onPatientCreated={vi.fn()}
      />
    )

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalled()
  })
})
