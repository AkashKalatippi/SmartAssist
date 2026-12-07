import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

const {
  mockVoiceRecorder,
  mockPreferences,
  mockNativeSettings,
  mockApiFetch,
} = vi.hoisted(() => ({
  mockVoiceRecorder: {
    canDeviceVoiceRecord: vi.fn(),
    hasAudioRecordingPermission: vi.fn(),
    requestAudioRecordingPermission: vi.fn(),
    startRecording: vi.fn(),
    stopRecording: vi.fn(),
  },
  mockPreferences: {
    get: vi.fn(),
    set: vi.fn(),
    remove: vi.fn(),
    clear: vi.fn(),
  },
  mockNativeSettings: {
    openAndroid: vi.fn(),
  },
  mockApiFetch: vi.fn(),
}))

vi.mock('@capacitor/core', () => ({
  Capacitor: { isNativePlatform: () => true, getPlatform: () => 'android' },
}))
vi.mock('@capacitor/preferences', () => ({ Preferences: mockPreferences }))
vi.mock('@capacitor/geolocation', () => ({
  Geolocation: {
    getCurrentPosition: vi.fn(),
    watchPosition: vi.fn(() => Promise.resolve('w-1')),
    clearWatch: vi.fn(),
  },
}))
vi.mock('@capacitor/device', () => ({
  Device: { getBatteryInfo: vi.fn().mockResolvedValue({ batteryLevel: 0.85, isCharging: false }) },
}))
vi.mock('@capacitor/local-notifications', () => ({
  LocalNotifications: {
    createChannel: vi.fn(),
    registerActionTypes: vi.fn(),
    addListener: vi.fn(() => Promise.resolve({ remove: vi.fn() })),
    checkPermissions: vi.fn().mockResolvedValue({ display: 'granted' }),
    requestPermissions: vi.fn().mockResolvedValue({ display: 'granted' }),
  },
}))
vi.mock('@capacitor/push-notifications', () => ({
  PushNotifications: {
    checkPermissions: vi.fn().mockResolvedValue({ receive: 'denied' }),
    addListener: vi.fn(() => Promise.resolve({ remove: vi.fn() })),
  },
}))
vi.mock('@capacitor/haptics', () => ({
  Haptics: { impact: vi.fn(), vibrate: vi.fn(), notification: vi.fn() },
  ImpactStyle: { Heavy: 'HEAVY', Light: 'LIGHT', Medium: 'MEDIUM' },
  NotificationType: { Error: 'ERROR', Warning: 'WARNING', Success: 'SUCCESS' },
}))
vi.mock('@capacitor/network', () => ({
  Network: {
    getStatus: vi.fn().mockResolvedValue({ connected: true, connectionType: 'wifi' }),
    addListener: vi.fn(() => Promise.resolve({ remove: vi.fn() })),
  },
}))
vi.mock('@capacitor/app', () => ({
  App: {
    addListener: vi.fn(() => Promise.resolve({ remove: vi.fn() })),
    exitApp: vi.fn(),
  },
}))
vi.mock('@capacitor/browser', () => ({ Browser: { open: vi.fn() } }))
vi.mock('@capacitor/share', () => ({ Share: { share: vi.fn() } }))
vi.mock('@capacitor/status-bar', () => ({ StatusBar: {}, Style: {} }))
vi.mock('@capacitor/splash-screen', () => ({ SplashScreen: { hide: vi.fn(), show: vi.fn() } }))
vi.mock('@aparajita/capacitor-secure-storage', () => ({
  SecureStorage: {
    get: vi.fn(async ({ key }) => ({ value: key === 'smartassist_patient_token' ? 'pt-tok' : null })),
    set: vi.fn(),
    remove: vi.fn(),
    clear: vi.fn(),
  },
}))
vi.mock('capacitor-voice-recorder', () => ({ VoiceRecorder: mockVoiceRecorder }))
vi.mock('capacitor-native-settings', () => ({
  NativeSettings: mockNativeSettings,
  AndroidSettings: { ApplicationDetails: 'application_details' },
}))
vi.mock('../lib/api', () => ({
  apiFetch: mockApiFetch,
  apiFetchBlob: vi.fn(),
  getActiveApiBaseUrl: () => 'https://smartassist-2.onrender.com',
  subscribeApiDiagnostics: () => () => {},
  getApiDiagnostics: () => ({ state: 'ready', detail: '' }),
  wakeBackendWithBackoff: vi.fn().mockResolvedValue(true),
}))
vi.mock('../lib/streamClient', () => ({
  connectEventStream: () => () => {},
}))

import VoiceMessagesPanel from './VoiceMessagesPanel'
import PatientHomePage from '../pages/PatientHomePage'
import * as authTokenModule from '../lib/authToken'

describe('F3 Component integration with real NativePlatform', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:mock-audio-url')
    globalThis.URL.revokeObjectURL = vi.fn()
    window.scrollTo = vi.fn()
    mockPreferences.get.mockResolvedValue({ value: null })
    mockPreferences.set.mockResolvedValue(undefined)
    mockVoiceRecorder.canDeviceVoiceRecord.mockResolvedValue({ value: true })
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValue({ value: false })
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValue({ value: true })
    mockVoiceRecorder.startRecording.mockResolvedValue({ value: true })
    mockVoiceRecorder.stopRecording.mockResolvedValue({
      value: { recordDataBase64: btoa('fake-aac-audio'), msDuration: 2000, mimeType: 'audio/mp4' },
    })
  })

  it('Caregiver VoiceMessagesPanel mounts without throwing on ungranted mic, records, and uploads multipart FormData', async () => {
    mockApiFetch.mockImplementation(async (endpoint) => {
      if (endpoint.includes('/voice-messages') && !endpoint.includes('/read')) {
        return { items: [], has_more: false, unread_count: 0 }
      }
      return {}
    })

    render(<VoiceMessagesPanel patientId="pt-1" patientName="John" authToken="cg-tok" />)

    // Mounts without "Cannot read properties of undefined" and shows Allow Microphone prompt
    expect(await screen.findByRole('button', { name: /Allow Microphone/i })).toBeInTheDocument()
    expect(screen.queryByText(/Cannot read properties of undefined/i)).not.toBeInTheDocument()

    // Now simulate permission granted and record -> stop -> send
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValue({ value: true })
    fireEvent.click(screen.getByRole('button', { name: /Allow Microphone/i }))

    const recordBtn = await screen.findByTestId('start-record-btn')
    fireEvent.click(recordBtn)

    const stopBtn = await screen.findByTestId('stop-record-btn')
    fireEvent.click(stopBtn)

    const sendBtn = await screen.findByTestId('send-voice-note-btn')
    fireEvent.click(sendBtn)

    await waitFor(() => {
      const uploadCall = mockApiFetch.mock.calls.find(
        ([ep, opts]) => ep === '/api/patients/pt-1/voice-messages' && opts?.method === 'POST'
      )
      expect(uploadCall).toBeTruthy()
      expect(uploadCall[1].body).toBeInstanceOf(FormData)
    })
  })

  it('PatientHomePage mounts without throwing on ungranted mic, records, and uploads multipart FormData', async () => {
    vi.spyOn(authTokenModule, 'readStoredPatientToken').mockReturnValue('pt-tok')
    mockApiFetch.mockImplementation(async (endpoint) => {
      if (endpoint === '/api/patient-portal/me') {
        return {
          id: 'pt-1',
          name: 'John',
          can_patient_pause_sharing: true,
          safe_zones: [],
          emergency_contacts: [],
          caregivers: ['Sarah Caregiver'],
        }
      }
      if (endpoint === '/api/patient-portal/status') return { geofence_status: 'INSIDE', safe_zones: [] }
      if (endpoint.includes('/doses/today') || endpoint === '/api/patient-portal/medications') return []
      if (endpoint === '/api/patient-portal/voice-messages') return { items: [], has_more: false, unread_count: 0 }
      if (endpoint.includes('/user-notifications')) return { items: [], unread_count: 0 }
      return {}
    })

    render(
      <MemoryRouter>
        <PatientHomePage />
      </MemoryRouter>
    )

    const messagesTab = await screen.findByTestId('patient-nav-messages')
    fireEvent.click(messagesTab)

    const talkBtn = await screen.findByRole('button', { name: /Talk to Caretaker/i })
    fireEvent.click(talkBtn)

    const allowBtn = await screen.findByTestId('patient-mic-allow-btn')
    expect(allowBtn).toBeInTheDocument()
    expect(screen.queryByText(/Cannot read properties of undefined/i)).not.toBeInTheDocument()

    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValue({ value: true })
    fireEvent.click(allowBtn)

    const recordBtn = await screen.findByTestId('patient-start-record-btn')
    fireEvent.click(recordBtn)

    const stopBtn = await screen.findByTestId('patient-stop-record-btn')
    fireEvent.click(stopBtn)

    const sendBtn = await screen.findByRole('button', { name: /Send/i })
    fireEvent.click(sendBtn)

    await waitFor(() => {
      const uploadCall = mockApiFetch.mock.calls.find(
        ([ep, opts]) => ep === '/api/patient-portal/voice-messages' && opts?.method === 'POST'
      )
      expect(uploadCall).toBeTruthy()
      expect(uploadCall[1].body).toBeInstanceOf(FormData)
    })
    sessionStorage.clear()
  })
})
