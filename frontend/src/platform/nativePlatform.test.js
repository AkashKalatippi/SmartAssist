import { describe, it, expect, vi, beforeEach } from 'vitest'
import fs from 'node:fs'
import path from 'node:path'

const {
  mockVoiceRecorder,
  mockPreferences,
  mockNativeSettings,
  mockSecureStorage,
  mockApp,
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
  mockSecureStorage: {
    get: vi.fn(),
    set: vi.fn(),
    remove: vi.fn(),
    clear: vi.fn(),
  },
  mockApp: {
    addListener: vi.fn(() => Promise.resolve({ remove: vi.fn() })),
    exitApp: vi.fn(),
  },
}))

vi.mock('@capacitor/preferences', () => ({ Preferences: mockPreferences }))
vi.mock('@capacitor/geolocation', () => ({ Geolocation: {} }))
vi.mock('@capacitor/device', () => ({ Device: { getBatteryInfo: vi.fn().mockResolvedValue({ batteryLevel: 0.9, isCharging: false }) } }))
vi.mock('@capacitor/local-notifications', () => ({ LocalNotifications: {} }))
vi.mock('@capacitor/push-notifications', () => ({ PushNotifications: {} }))
vi.mock('@capacitor/haptics', () => ({ Haptics: { impact: vi.fn(), vibrate: vi.fn(), notification: vi.fn() }, ImpactStyle: {}, NotificationType: {} }))
vi.mock('@capacitor/network', () => ({ Network: { getStatus: vi.fn().mockResolvedValue({ connected: true, connectionType: 'wifi' }), addListener: vi.fn(() => Promise.resolve({ remove: vi.fn() })) } }))
vi.mock('@capacitor/app', () => ({ App: mockApp }))
vi.mock('@capacitor/browser', () => ({ Browser: {} }))
vi.mock('@capacitor/share', () => ({ Share: {} }))
vi.mock('@capacitor/status-bar', () => ({ StatusBar: {}, Style: {} }))
vi.mock('@capacitor/splash-screen', () => ({ SplashScreen: { hide: vi.fn() } }))
vi.mock('@aparajita/capacitor-secure-storage', () => ({ SecureStorage: mockSecureStorage }))
vi.mock('capacitor-voice-recorder', () => ({ VoiceRecorder: mockVoiceRecorder }))
vi.mock('capacitor-native-settings', () => ({
  NativeSettings: mockNativeSettings,
  AndroidSettings: { ApplicationDetails: 'application_details' },
}))

import { nativePlatform } from './native'

describe('Platform object-literal sibling `this` audit (F1)', () => {
  it('native.js and web.js never reference sibling platform fields via `this.`', () => {
    const siblingPattern = /\bthis\.(preferences|secureStorage|network|notifications|battery|geolocation|haptics|openExternal|share|appLifecycle|statusBar|splashScreen|voiceRecorder)\b/
    for (const file of ['native.js', 'web.js']) {
      const src = fs.readFileSync(path.resolve(__dirname, file), 'utf8')
      expect(src, `${file} must not reference sibling platform fields via this.<field>`).not.toMatch(siblingPattern)
    }
  })
})

describe('Real NativePlatform voiceRecorder regression (F0-F3)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockVoiceRecorder.canDeviceVoiceRecord.mockResolvedValue({ value: true })
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValue({ value: false })
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValue({ value: false })
    mockVoiceRecorder.startRecording.mockResolvedValue({ value: true })
    mockVoiceRecorder.stopRecording.mockResolvedValue({
      value: { recordDataBase64: btoa('fake-aac-bytes'), msDuration: 2400, mimeType: 'audio/mp4' },
    })
    mockPreferences.get.mockResolvedValue({ value: null })
    mockPreferences.set.mockResolvedValue(undefined)
  })

  it('getPermissionState covers granted, not-yet-asked, denied, permanently-denied, unsupported, plugin throw, and Preferences.get throw', async () => {
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValueOnce({ value: true })
    expect((await nativePlatform.voiceRecorder.getPermissionState()).state).toBe('granted')

    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValue({ value: false })
    mockPreferences.get.mockResolvedValueOnce({ value: null })
    expect((await nativePlatform.voiceRecorder.getPermissionState()).state).toBe('not-yet-asked')

    mockPreferences.get.mockResolvedValueOnce({ value: '1' })
    expect((await nativePlatform.voiceRecorder.getPermissionState()).state).toBe('denied')

    mockPreferences.get.mockResolvedValueOnce({ value: '2' })
    expect((await nativePlatform.voiceRecorder.getPermissionState()).state).toBe('permanently-denied')

    mockVoiceRecorder.canDeviceVoiceRecord.mockResolvedValueOnce({ value: false })
    expect((await nativePlatform.voiceRecorder.getPermissionState()).state).toBe('unsupported')

    mockVoiceRecorder.canDeviceVoiceRecord.mockRejectedValueOnce(new Error('Hardware failure'))
    expect((await nativePlatform.voiceRecorder.getPermissionState()).state).toBe('error')

    mockPreferences.get.mockRejectedValueOnce(new Error('Prefs read failed'))
    expect((await nativePlatform.voiceRecorder.getPermissionState()).state).toBe('not-yet-asked')
  })

  it('requestPermission covers granted, denied once, denied twice, unsupported, and Preferences.get/set throwing', async () => {
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValueOnce({ value: true })
    expect(await nativePlatform.voiceRecorder.requestPermission()).toMatchObject({ granted: true, state: 'granted' })

    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValue({ value: false })
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValueOnce({ value: true })
    expect(await nativePlatform.voiceRecorder.requestPermission()).toMatchObject({ granted: true, state: 'granted' })

    mockPreferences.get.mockResolvedValueOnce({ value: null })
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValueOnce({ value: false })
    expect(await nativePlatform.voiceRecorder.requestPermission()).toMatchObject({ granted: false, state: 'denied' })

    mockPreferences.get.mockResolvedValueOnce({ value: '1' })
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValueOnce({ value: false })
    expect(await nativePlatform.voiceRecorder.requestPermission()).toMatchObject({ granted: false, state: 'permanently-denied' })

    mockVoiceRecorder.canDeviceVoiceRecord.mockResolvedValueOnce({ value: false })
    expect(await nativePlatform.voiceRecorder.requestPermission()).toMatchObject({ granted: false, state: 'unsupported' })

    // Preferences.get and Preferences.set both throw -> must still call requestAudioRecordingPermission
    mockPreferences.get.mockRejectedValueOnce(new Error('Prefs get boom'))
    mockPreferences.set.mockRejectedValueOnce(new Error('Prefs set boom'))
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValueOnce({ value: true })
    const res = await nativePlatform.voiceRecorder.requestPermission()
    expect(res).toMatchObject({ granted: true, state: 'granted' })
    expect(mockVoiceRecorder.requestAudioRecordingPermission).toHaveBeenCalled()
  })

  it('startRecording/stopRecording covers success (audio/mp4 blob), stale-permission fallback, permission denied, and busy mic', async () => {
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValueOnce({ value: true })
    await expect(nativePlatform.voiceRecorder.startRecording()).resolves.toEqual({ recording: true })
    const stopped = await nativePlatform.voiceRecorder.stopRecording()
    expect(stopped.mimeType).toBe('audio/mp4')
    expect(stopped.blob).toBeInstanceOf(Blob)
    expect(stopped.blob.type).toBe('audio/mp4')

    // Stale hasAudioRecordingPermission=false even though user allowed in Settings -> tries VoiceRecorder.startRecording() once and succeeds
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValueOnce({ value: false })
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValueOnce({ value: false })
    mockVoiceRecorder.startRecording.mockResolvedValueOnce({ value: true })
    await expect(nativePlatform.voiceRecorder.startRecording()).resolves.toEqual({ recording: true })

    // True permission denied
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValueOnce({ value: false })
    mockVoiceRecorder.requestAudioRecordingPermission.mockResolvedValueOnce({ value: false })
    mockVoiceRecorder.startRecording.mockRejectedValueOnce({ code: 'MISSING_PERMISSION', message: 'MISSING_PERMISSION' })
    await expect(nativePlatform.voiceRecorder.startRecording()).rejects.toMatchObject({ code: 'PERMISSION_DENIED' })

    // Busy microphone
    mockVoiceRecorder.hasAudioRecordingPermission.mockResolvedValueOnce({ value: true })
    mockVoiceRecorder.startRecording.mockRejectedValueOnce({ code: 'MICROPHONE_BEING_USED', message: 'MICROPHONE_BEING_USED' })
    await expect(nativePlatform.voiceRecorder.startRecording()).rejects.toMatchObject({ code: 'HARDWARE_BUSY' })
  })
})
