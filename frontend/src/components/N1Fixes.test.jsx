import React from 'react'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import VoiceMessagesPanel from './VoiceMessagesPanel'
import VoiceChatThread from './VoiceChatThread'
import * as api from '../lib/api'
import { platform } from '../platform'

describe('N1 Regression Tests: Mic Permission States & Server-Driven Read State', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('N1-A: renders distinct mic states (not-yet-asked, permanently-denied Open Settings, and hardware busy error)', async () => {
    vi.spyOn(api, 'apiFetch').mockResolvedValue({
      items: [],
      has_more: false,
      next_before_id: null,
      unread_count: 0,
    })

    // 1. Permanently denied -> shows Open Settings button
    vi.spyOn(platform.voiceRecorder, 'getPermissionState').mockResolvedValue({
      state: 'permanently-denied',
      reason: 'Microphone permission is blocked. Open Android Settings to enable Microphone.',
    })
    const openSettingsSpy = vi.spyOn(platform.voiceRecorder, 'openSettings').mockResolvedValue(true)

    const { unmount } = render(<VoiceMessagesPanel patientId="p-1" authToken="tok-1" />)
    await waitFor(() => expect(screen.getByTestId('mic-open-settings-btn')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('mic-open-settings-btn'))
    expect(openSettingsSpy).toHaveBeenCalledTimes(1)
    unmount()

    // 2. Not yet asked -> shows Allow Microphone button
    vi.spyOn(platform.voiceRecorder, 'getPermissionState').mockResolvedValue({
      state: 'not-yet-asked',
      reason: 'Microphone access is needed to send voice notes.',
    })
    const reqSpy = vi.spyOn(platform.voiceRecorder, 'requestPermission').mockResolvedValue({
      granted: true,
      state: 'granted',
    })

    const { unmount: unmount2 } = render(<VoiceMessagesPanel patientId="p-1" authToken="tok-1" />)
    await waitFor(() => expect(screen.getByTestId('mic-allow-btn')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('mic-allow-btn'))
    await waitFor(() => expect(reqSpy).toHaveBeenCalledTimes(1))
    unmount2()

    // 3. Hardware busy -> never mislabeled as "permission denied"
    vi.spyOn(platform.voiceRecorder, 'getPermissionState').mockResolvedValue({ state: 'granted', reason: '' })
    vi.spyOn(platform.voiceRecorder, 'startRecording').mockRejectedValue(
      new Error('Microphone is currently in use by another app or call.'),
    )
    render(<VoiceMessagesPanel patientId="p-1" authToken="tok-1" />)
    await waitFor(() => expect(screen.getByTestId('start-record-btn')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('start-record-btn'))
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/in use by another app/i)
      expect(screen.getByRole('alert')).not.toHaveTextContent(/permission denied/i)
    })
  })

  it('N1-B: marks visible incoming messages read on server and separates Read vs Listened ticks', async () => {
    const fetchSpy = vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint, opts) => {
      if (endpoint.includes('/voice-messages/read') && opts?.method === 'POST') {
        return { marked_count: 1, message_ids: ['m-1'], unread_count: 0 }
      }
      return {
        items: [
          {
            id: 'm-1',
            patient_id: 'p-1',
            sender_role: 'PATIENT',
            sender_name: 'Patient',
            mime_type: 'audio/mp4',
            duration_seconds: 3.0,
            size_bytes: 1000,
            status: 'SENT',
            created_at: new Date().toISOString(),
            read_at: null,
            listened_at: null,
            audio_url: '/api/patients/p-1/voice-messages/m-1/audio',
          },
        ],
        has_more: false,
        next_before_id: null,
        unread_count: 1,
      }
    })

    const onUnreadChange = vi.fn()
    render(<VoiceMessagesPanel patientId="p-1" authToken="tok-1" onUnreadChange={onUnreadChange} />)

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        '/api/patients/p-1/voice-messages/read',
        expect.objectContaining({ method: 'POST', body: { message_ids: ['m-1'] } }),
      )
      expect(onUnreadChange).toHaveBeenCalledWith(0)
    })

    // VoiceChatThread shows "Read" when read_at is set even if not listened yet
    render(
      <VoiceChatThread
        ownRole="CAREGIVER"
        messages={[
          {
            id: 'm-2',
            sender_role: 'CAREGIVER',
            sender_name: 'Caregiver',
            text_content: 'Take care',
            status: 'SENT',
            read_at: new Date().toISOString(),
            listened_at: null,
            created_at: new Date().toISOString(),
          },
        ]}
      />,
    )
    expect(screen.getAllByText('Read').length).toBeGreaterThanOrEqual(1)
  })
})
