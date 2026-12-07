import { render, screen, fireEvent, waitFor, act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import SOSButton from './SOSButton'
import * as apiModule from '../lib/api'

describe('SOSButton Component (T7)', () => {
  let apiFetchMock

  beforeEach(() => {
    vi.useFakeTimers()
    apiFetchMock = vi.spyOn(apiModule, 'apiFetch').mockImplementation(async (path, options = {}) => {
      if (path === '/api/patient-portal/sos/active') {
        return null
      }
      if (path === '/api/patient-portal/sos' && options.method === 'POST') {
        return {
          id: 'sos-123',
          patient_id: 'pat-1',
          status: 'active',
          latitude: 12.9716,
          longitude: 77.5946,
          triggered_at: new Date().toISOString(),
        }
      }
      if (path === '/api/patient-portal/sos/cancel' && options.method === 'POST') {
        return {
          id: 'sos-123',
          patient_id: 'pat-1',
          status: 'cancelled',
          cancelled_at: new Date().toISOString(),
        }
      }
      return {}
    })
  })

  afterEach(() => {
    vi.clearAllTimers()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('renders initial idle state with emergency trigger button', async () => {
    render(<SOSButton token="test-token" currentCoords={{ latitude: 12.97, longitude: 77.59 }} />)

    expect(screen.getByText(/Emergency Assistance/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /trigger sos/i })).toBeInTheDocument()
    expect(screen.getByText(/technical notification tool/i)).toBeInTheDocument()
  })

  it('initiates countdown when TRIGGER SOS is clicked', async () => {
    render(<SOSButton token="test-token" />)

    const triggerBtn = screen.getByRole('button', { name: /trigger sos/i })
    fireEvent.click(triggerBtn)

    expect(screen.getByText(/SOS Alert Initiated/i)).toBeInTheDocument()
    expect(screen.getByText(/CANCEL \(False Alarm\)/i)).toBeInTheDocument()
    expect(screen.getByText(/Send Immediately/i)).toBeInTheDocument()
  })

  it('cancels countdown locally without hitting the server when False Alarm is clicked', async () => {
    const onStatusChange = vi.fn()
    render(<SOSButton token="test-token" onStatusChange={onStatusChange} />)

    // Start countdown
    fireEvent.click(screen.getByRole('button', { name: /trigger sos/i }))
    expect(screen.getByText(/CANCEL \(False Alarm\)/i)).toBeInTheDocument()

    // Advance 3 seconds
    act(() => {
      vi.advanceTimersByTime(3000)
    })

    // Click False Alarm
    fireEvent.click(screen.getByText(/CANCEL \(False Alarm\)/i))

    // Returns to idle
    expect(screen.getByRole('button', { name: /trigger sos/i })).toBeInTheDocument()
    expect(screen.getByText(/SOS cancelled before sending/i)).toBeInTheDocument()

    // Verify no POST was made to /sos
    const postCalls = apiFetchMock.mock.calls.filter(([path, opts]) => path === '/api/patient-portal/sos' && opts?.method === 'POST')
    expect(postCalls.length).toBe(0)
  })

  it('dispatches SOS when Send Immediately is clicked during countdown', async () => {
    const onStatusChange = vi.fn()
    render(
      <SOSButton
        token="test-token"
        currentCoords={{ latitude: 12.9716, longitude: 77.5946 }}
        onStatusChange={onStatusChange}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /trigger sos/i }))
    const sendNowBtn = screen.getByText(/Send Immediately/i)

    await act(async () => {
      fireEvent.click(sendNowBtn)
    })

    expect(apiFetchMock).toHaveBeenCalledWith(
      '/api/patient-portal/sos',
      expect.objectContaining({
        method: 'POST',
        token: 'test-token',
        body: { latitude: 12.9716, longitude: 77.5946 },
      })
    )

    expect(screen.getByText(/ACTIVE SOS DISPATCHED/i)).toBeInTheDocument()
    expect(screen.getByText(/I'm OK — Cancel SOS/i)).toBeInTheDocument()
    expect(onStatusChange).toHaveBeenCalledWith('active')
  })

  it('successfully cancels active SOS post-dispatch via I am OK button', async () => {
    const onStatusChange = vi.fn()
    render(<SOSButton token="test-token" onStatusChange={onStatusChange} />)

    // Trigger and send immediately
    fireEvent.click(screen.getByRole('button', { name: /trigger sos/i }))
    await act(async () => {
      fireEvent.click(screen.getByText(/Send Immediately/i))
    })

    expect(screen.getByText(/ACTIVE SOS DISPATCHED/i)).toBeInTheDocument()

    // Patient clicks "I'm OK — Cancel SOS"
    const cancelSosBtn = screen.getByRole('button', { name: /I'm OK — Cancel SOS/i })
    await act(async () => {
      fireEvent.click(cancelSosBtn)
    })

    // Verify POST was made to /api/patient-portal/sos/cancel
    expect(apiFetchMock).toHaveBeenCalledWith(
      '/api/patient-portal/sos/cancel',
      expect.objectContaining({
        method: 'POST',
        token: 'test-token',
      })
    )

    // Resets to idle with confirmation message
    expect(screen.getByRole('button', { name: /trigger sos/i })).toBeInTheDocument()
    expect(screen.getByText(/SOS cancelled. Caregivers have been notified that you are OK./i)).toBeInTheDocument()
    expect(onStatusChange).toHaveBeenCalledWith('idle')
  })

  it('mounts directly into active state if active SOS already exists on server', async () => {
    apiFetchMock.mockImplementation(async (path) => {
      if (path === '/api/patient-portal/sos/active') {
        return {
          id: 'sos-existing',
          status: 'active',
          latitude: 12.97,
          longitude: 77.59,
        }
      }
      return null
    })

    await act(async () => {
      render(<SOSButton token="test-token" />)
    })

    expect(screen.getByText(/ACTIVE SOS DISPATCHED/i)).toBeInTheDocument()
    expect(screen.getByText(/I'm OK — Cancel SOS/i)).toBeInTheDocument()
  })
})

