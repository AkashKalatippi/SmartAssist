import React from 'react'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { vi, describe, it, expect, beforeEach, afterEach } from 'vitest'
import VoiceMessagesPanel from './VoiceMessagesPanel'
import * as apiModule from '../lib/api'

vi.mock('../lib/api', () => ({
  apiFetch: vi.fn(),
  apiFetchBlob: vi.fn(),
  API_BASE_URL: 'http://localhost:8000',
}))

describe('VoiceMessagesPanel Component', () => {
  const mockPatientId = 'patient-uuid-123'
  const mockToken = 'mock-auth-token'

  const sampleMessages = [
    {
      id: 'msg-1',
      patient_id: mockPatientId,
      sender_role: 'PATIENT',
      sender_name: 'John Doe',
      mime_type: 'audio/webm',
      duration_seconds: 15.0,
      size_bytes: 35000,
      text_content: null,
      status: 'DELIVERED',
      created_at: new Date(Date.now() - 300000).toISOString(),
      listened_at: null,
      audio_url: '/api/patients/patient-uuid-123/voice-messages/msg-1/audio',
    },
    {
      id: 'msg-2',
      patient_id: mockPatientId,
      sender_role: 'CAREGIVER',
      sender_name: 'Jane Caregiver',
      mime_type: 'audio/webm',
      duration_seconds: 0.0,
      size_bytes: 0,
      text_content: 'Hi John, I am on my way home!',
      status: 'LISTENED',
      created_at: new Date(Date.now() - 100000).toISOString(),
      listened_at: new Date(Date.now() - 50000).toISOString(),
      audio_url: null,
    },
  ]

  beforeEach(() => {
    vi.clearAllMocks()
    apiModule.apiFetch.mockResolvedValue({
      items: sampleMessages,
      has_more: false,
      next_before_id: null,
      unread_count: 1,
    })
    apiModule.apiFetchBlob.mockResolvedValue(
      new Blob([new Uint8Array([1, 2, 3])], { type: 'audio/webm' })
    )
    vi.stubGlobal('URL', {
      ...globalThis.URL,
      createObjectURL: vi.fn().mockReturnValue('blob:voice-panel-mock-1'),
      revokeObjectURL: vi.fn(),
    })
    window.HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue()
    window.HTMLMediaElement.prototype.pause = vi.fn()

    // Mock speechSynthesis
    global.SpeechSynthesisUtterance = class MockSpeechSynthesisUtterance {
      constructor(text) {
        this.text = text
        this.rate = 1.0
        this.pitch = 1.0
      }
    }
    window.speechSynthesis = {
      speak: vi.fn(),
      cancel: vi.fn(),
      getVoices: vi.fn().mockReturnValue([]),
    }
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('renders messages and handles empty state gracefully', async () => {
    apiModule.apiFetch.mockResolvedValueOnce({
      items: [],
      has_more: false,
      next_before_id: null,
      unread_count: 0,
    })
    render(<VoiceMessagesPanel patientId={mockPatientId} authToken={mockToken} />)

    expect(screen.getByText(/Loading voice messages/i)).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByText(/No voice messages yet/i)).toBeInTheDocument()
    })
  })

  it('renders patient and caregiver messages with audio player and text content', async () => {
    render(<VoiceMessagesPanel patientId={mockPatientId} authToken={mockToken} />)

    await waitFor(() => {
      expect(screen.getByText('Patient Voice Note')).toBeInTheDocument()
      expect(screen.getByText(/Hi John, I am on my way home!/i)).toBeInTheDocument()
    })

    // Custom audio player should be rendered for msg-1
    const playPauseBtn = screen.getByTestId('audio-play-pause-btn')
    expect(playPauseBtn).toBeInTheDocument()

    // Speed multiplier pill
    const speedBtn = screen.getByTestId('audio-speed-btn')
    expect(speedBtn).toHaveTextContent('1x')

    // Cycle playback speed
    fireEvent.click(speedBtn)
    expect(speedBtn).toHaveTextContent('1.25x')
  })

  it('marks patient voice message as listened when played', async () => {
    apiModule.apiFetch.mockImplementation((endpoint) => {
      if (endpoint.includes('/listened')) {
        return Promise.resolve({
          ...sampleMessages[0],
          status: 'LISTENED',
          listened_at: new Date().toISOString(),
        })
      }
      return Promise.resolve({
        items: sampleMessages,
        has_more: false,
        next_before_id: null,
        unread_count: 1,
      })
    })

    render(<VoiceMessagesPanel patientId={mockPatientId} authToken={mockToken} />)

    await waitFor(() => {
      expect(screen.getByText('Patient Voice Note')).toBeInTheDocument()
    })

    const playPauseBtn = screen.getByTestId('audio-play-pause-btn')
    fireEvent.click(playPauseBtn)

    await waitFor(() => {
      expect(apiModule.apiFetch).toHaveBeenCalledWith(
        `/api/patients/${mockPatientId}/voice-messages/msg-1/listened`,
        expect.objectContaining({ method: 'POST', token: mockToken })
      )
    })
  })

  it('switches between voice mode and text speech note mode', async () => {
    render(<VoiceMessagesPanel patientId={mockPatientId} authToken={mockToken} />)

    await waitFor(() => {
      expect(screen.getByTestId('mode-text-btn')).toBeInTheDocument()
    })

    // Click text mode
    fireEvent.click(screen.getByTestId('mode-text-btn'))
    expect(screen.getByTestId('speech-note-input')).toBeInTheDocument()

    // Type speech note and test preview
    fireEvent.change(screen.getByTestId('speech-note-input'), {
      target: { value: 'Don’t worry, everything is okay.' },
    })
    expect(screen.getByText('Test Voice')).toBeInTheDocument()
    fireEvent.click(screen.getByText('Test Voice'))
    expect(window.speechSynthesis.speak).toHaveBeenCalled()

    // Submit speech note
    apiModule.apiFetch.mockResolvedValueOnce({
      id: 'msg-3',
      text_content: 'Don’t worry, everything is okay.',
    })

    fireEvent.click(screen.getByTestId('send-speech-note-btn'))

    await waitFor(() => {
      expect(apiModule.apiFetch).toHaveBeenCalledWith(
        `/api/patients/${mockPatientId}/voice-messages`,
        expect.objectContaining({ method: 'POST' })
      )
    })
  })

  it('supports cursor pagination with Load older messages when has_more is true', async () => {
    const olderMsg = {
      id: 'msg-0',
      patient_id: mockPatientId,
      sender_role: 'CAREGIVER',
      sender_name: 'Jane Caregiver',
      mime_type: 'audio/webm',
      duration_seconds: 0.0,
      size_bytes: 0,
      text_content: 'Earlier comforting message!',
      status: 'SENT',
      created_at: new Date(Date.now() - 900000).toISOString(),
      listened_at: null,
      audio_url: null,
    }

    apiModule.apiFetch.mockImplementation((endpoint) => {
      if (endpoint.includes('before_id=msg-1')) {
        return Promise.resolve({
          items: [olderMsg],
          has_more: false,
          next_before_id: null,
          unread_count: 1,
        })
      }
      return Promise.resolve({
        items: sampleMessages,
        has_more: true,
        next_before_id: 'msg-1',
        unread_count: 1,
      })
    })

    render(<VoiceMessagesPanel patientId={mockPatientId} authToken={mockToken} />)

    const loadOlderBtn = await screen.findByRole('button', { name: /Load older messages/i })
    fireEvent.click(loadOlderBtn)

    await waitFor(() => {
      expect(screen.getByText(/Earlier comforting message!/i)).toBeInTheDocument()
    })
  })
})
