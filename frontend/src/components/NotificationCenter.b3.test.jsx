import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import NotificationCenter from './NotificationCenter'
import * as apiModule from '../lib/api'

describe('NotificationCenter Unified Inbox & Sticky Toasts (B3)', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('loads server user_notifications, groups Critical/Regular, marks read, and keeps CRITICAL toast sticky', async () => {
    const apiSpy = vi.spyOn(apiModule, 'apiFetch').mockImplementation(async (url, opts) => {
      if (url.startsWith('/api/user-notifications/preferences')) {
        if (opts?.method === 'PATCH') {
          return { quiet_hours_enabled: true, sound_enabled: true }
        }
        return {
          push_enabled: true,
          sound_enabled: true,
          quiet_hours_enabled: false,
          quiet_hours_start: '22:00',
          quiet_hours_end: '07:00',
        }
      }
      if (url.startsWith('/api/user-notifications/read')) {
        return { updated_count: 1, unread_count: 0 }
      }
      if (url.startsWith('/api/user-notifications')) {
        return {
          items: [
            {
              id: 'un-1',
              category: 'sos',
              event_type: 'SOS',
              severity: 'CRITICAL',
              title: 'EMERGENCY SOS',
              body: 'Patient triggered SOS emergency!',
              action_url: '/dashboard?patient_id=p1&tab=sos',
              read_at: null,
              created_at: new Date().toISOString(),
            },
            {
              id: 'un-2',
              category: 'voice_message',
              event_type: 'VOICE_MESSAGE',
              severity: 'LOW',
              title: 'New Voice Note',
              body: 'Hello from patient',
              action_url: '/dashboard?patient_id=p1&tab=messages',
              read_at: null,
              created_at: new Date().toISOString(),
            },
          ],
          unread_count: 2,
          has_more: false,
        }
      }
      return {}
    })

    const onNavigateUrl = vi.fn()
    render(
      <NotificationCenter
        authToken="cg-jwt"
        mode="caregiver"
        incomingEvent={{
          id: 'evt-crit-1',
          title: 'EMERGENCY SOS',
          body: 'Live distress signal!',
          severity: 'CRITICAL',
          category: 'sos',
          action_url: '/dashboard?patient_id=p1&tab=sos',
        }}
        onNavigateUrl={onNavigateUrl}
      />
    )

    // Sticky toast appears with explicit dismiss button
    expect(await screen.findByText(/Live distress signal!/i)).toBeInTheDocument()
    const dismissBtn = screen.getByRole('button', { name: /Dismiss toast/i })
    expect(dismissBtn).toBeInTheDocument()

    // Open notification inbox & inspect groups
    fireEvent.click(screen.getByRole('button', { name: /open notifications/i }))
    await waitFor(() => {
      expect(screen.getByText(/Urgent & Critical/i)).toBeInTheDocument()
      expect(screen.getByText(/Recent Updates/i)).toBeInTheDocument()
    })

    // Toggle quiet hours persists to PATCH /preferences
    fireEvent.click(screen.getByRole('button', { name: /Toggle quiet hours/i }))
    await waitFor(() => {
      expect(apiSpy).toHaveBeenCalledWith(
        '/api/user-notifications/preferences',
        expect.objectContaining({ method: 'PATCH' })
      )
    })

    // Mark all read persists to POST /read
    fireEvent.click(screen.getByRole('button', { name: /mark all read/i }))
    await waitFor(() => {
      expect(apiSpy).toHaveBeenCalledWith(
        '/api/user-notifications/read',
        expect.objectContaining({ method: 'POST', body: { mark_all: true } })
      )
    })
  })
})
