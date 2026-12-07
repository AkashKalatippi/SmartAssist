/**
 * Native Platform Implementation for SmartAssist using Capacitor.
 * Interacts with Android native device APIs and plugins.
 */

import { Preferences } from '@capacitor/preferences'
import { Geolocation } from '@capacitor/geolocation'
import { Device } from '@capacitor/device'
import { LocalNotifications } from '@capacitor/local-notifications'
import { PushNotifications } from '@capacitor/push-notifications'
import { Haptics, ImpactStyle, NotificationType } from '@capacitor/haptics'
import { Network } from '@capacitor/network'
import { App } from '@capacitor/app'
import { Browser } from '@capacitor/browser'
import { Share } from '@capacitor/share'
import { StatusBar, Style } from '@capacitor/status-bar'
import { SplashScreen } from '@capacitor/splash-screen'
import { SecureStorage } from '@aparajita/capacitor-secure-storage'
import { VoiceRecorder } from 'capacitor-voice-recorder'
import { NativeSettings, AndroidSettings } from 'capacitor-native-settings'

const MIC_ASKED_KEY = 'smartassist_mic_permission_asked_count'

async function getMicAskedCount() {
  try {
    const { value } = await Preferences.get({ key: MIC_ASKED_KEY })
    if (value === null || value === undefined) return 0
    const parsed = JSON.parse(value)
    return Number(parsed) || 0
  } catch (err) {
    console.warn('Could not read microphone prompt counter:', err?.message || err)
    return 0
  }
}

async function setMicAskedCount(count) {
  try {
    await Preferences.set({ key: MIC_ASKED_KEY, value: JSON.stringify(count) })
  } catch (err) {
    console.warn('Could not persist microphone prompt counter:', err?.message || err)
  }
}

function base64ToBlob(base64, mimeType = 'audio/aac') {
  const clean = String(base64 || '').replace(/^data:[^;]+;base64,/, '')
  const binary = atob(clean)
  const len = binary.length
  const bytes = new Uint8Array(len)
  for (let i = 0; i < len; i++) {
    bytes[i] = binary.charCodeAt(i)
  }
  return new Blob([bytes], { type: mimeType })
}

function classifyRecorderError(err) {
  const raw = String(err?.code || err?.message || err || '').toUpperCase()
  if (raw.includes('MISSING_PERMISSION') || raw.includes('PERMISSION')) {
    return { code: 'PERMISSION_DENIED', message: 'Microphone permission is required to record voice notes.' }
  }
  if (raw.includes('MICROPHONE_BEING_USED') || raw.includes('BUSY') || raw.includes('IN_USE')) {
    return { code: 'HARDWARE_BUSY', message: 'Microphone is currently in use by another app or call.' }
  }
  if (raw.includes('CANNOT_RECORD_ON_THIS_PHONE') || raw.includes('NOT_SUPPORTED') || raw.includes('UNAVAILABLE')) {
    return { code: 'UNSUPPORTED', message: 'Voice recording is not supported on this device hardware.' }
  }
  if (raw.includes('ALREADY_RECORDING')) {
    return { code: 'ALREADY_RECORDING', message: 'A voice recording is already in progress.' }
  }
  return { code: 'RECORDER_ERROR', message: err?.message || 'Could not start native voice recording.' }
}

class NativePlatform {
  isNative = true
  platformName = 'android'

  secureStorage = {
    async get(key) {
      try {
        const res = await SecureStorage.get({ key })
        return res?.value ?? null
      } catch {
        // Fallback to encrypted or private Preferences if SecureStorage plugin isn't active
        try {
          const res = await Preferences.get({ key })
          return res.value
        } catch {
          return null
        }
      }
    },
    async set(key, value) {
      try {
        await SecureStorage.set({ key, value: String(value) })
      } catch {
        try {
          await Preferences.set({ key, value: String(value) })
        } catch (err) {
          console.error('Native secureStorage.set failed:', err)
        }
      }
    },
    async remove(key) {
      try {
        await SecureStorage.remove({ key })
      } catch {
        try {
          await Preferences.remove({ key })
        } catch {
          // ignore
        }
      }
    },
    async clear() {
      try {
        await SecureStorage.clear()
      } catch {
        try {
          await Preferences.clear()
        } catch {
          // ignore
        }
      }
    },
  }

  preferences = {
    async get(key, defaultValue = null) {
      try {
        const { value } = await Preferences.get({ key })
        if (value === null || value === undefined) return defaultValue
        return JSON.parse(value)
      } catch {
        return defaultValue
      }
    },
    async set(key, value) {
      try {
        await Preferences.set({ key, value: JSON.stringify(value) })
      } catch (err) {
        console.error('Native preferences.set failed:', err)
      }
    },
    async remove(key) {
      try {
        await Preferences.remove({ key })
      } catch {
        // ignore
      }
    },
    async clear() {
      try {
        await Preferences.clear()
      } catch {
        // ignore
      }
    },
  }

  geolocation = {
    async getCurrentPosition(options = {}) {
      const pos = await Geolocation.getCurrentPosition({
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 0,
        ...options,
      })
      return {
        latitude: pos.coords.latitude,
        longitude: pos.coords.longitude,
        accuracy: pos.coords.accuracy,
        altitude: pos.coords.altitude,
        speed: pos.coords.speed,
        heading: pos.coords.heading,
        timestamp: pos.timestamp || Date.now(),
      }
    },
    _watchId: null,
    watchPosition(successCb, errorCb, options = {}) {
      let cancelled = false
      Geolocation.watchPosition(
        { enableHighAccuracy: true, timeout: 20000, maximumAge: 5000, ...options },
        (position, err) => {
          if (cancelled) return
          if (err) {
            if (errorCb) errorCb(err)
            return
          }
          if (position) {
            successCb({
              latitude: position.coords.latitude,
              longitude: position.coords.longitude,
              accuracy: position.coords.accuracy,
              altitude: position.coords.altitude,
              speed: position.coords.speed,
              heading: position.coords.heading,
              timestamp: position.timestamp || Date.now(),
            })
          }
        }
      ).then((id) => {
        this._watchId = id
      })
      return {
        id: () => this._watchId,
        clear: () => {
          cancelled = true
          if (this._watchId) {
            Geolocation.clearWatch({ id: this._watchId })
            this._watchId = null
          }
        },
      }
    },
    clearWatch(watchHandle) {
      if (watchHandle && typeof watchHandle.clear === 'function') {
        watchHandle.clear()
      } else if (this._watchId) {
        Geolocation.clearWatch({ id: this._watchId })
        this._watchId = null
      }
    },
    _bgWatchHandle: null,
    async startBackgroundTracking(optionsOrCallback = {}, maybeCallback) {
      let options = {}
      let callback = maybeCallback
      if (typeof optionsOrCallback === 'function') {
        callback = optionsOrCallback
      } else if (optionsOrCallback && typeof optionsOrCallback === 'object') {
        options = optionsOrCallback
      }

      if (this._bgWatchHandle) {
        this.clearWatch(this._bgWatchHandle)
        this._bgWatchHandle = null
      }
      if (typeof callback === 'function') {
        this._bgWatchHandle = this.watchPosition(callback, (err) => console.warn('Native BG tracking error:', err), {
          enableHighAccuracy: true,
          ...options,
        })
      }
      return { isTracking: true, mode: 'native-foreground-service' }
    },
    async stopBackgroundTracking() {
      if (this._bgWatchHandle) {
        this.clearWatch(this._bgWatchHandle)
        this._bgWatchHandle = null
      }
      return { isTracking: false }
    },
  }

  battery = {
    async getInfo() {
      try {
        const info = await Device.getBatteryInfo()
        const fraction = info.batteryLevel !== undefined ? info.batteryLevel : null
        const level = fraction !== null ? Math.round(fraction * 100) : null
        return {
          level,
          fraction,
          isCharging: Boolean(info.isCharging),
          isSupported: true,
        }
      } catch (err) {
        console.warn('Native Device.getBatteryInfo failed:', err)
        return {
          level: null,
          fraction: null,
          isCharging: null,
          isSupported: false,
        }
      }
    },
  }

  notifications = {
    async createDefaultChannels() {
      try {
        await LocalNotifications.createChannel({
          id: 'smartassist_critical',
          name: 'SOS & Critical Emergencies',
          description: 'Emergency SOS broadcasts and high-priority distress alerts',
          importance: 5,
          visibility: 1,
          vibration: true,
        })
        await LocalNotifications.createChannel({
          id: 'smartassist_alerts',
          name: 'Safety & Geofence Alerts',
          description: 'Geofence entry/exit and patient safety notifications',
          importance: 4,
          visibility: 1,
          vibration: true,
        })
        await LocalNotifications.createChannel({
          id: 'smartassist_medications',
          name: 'Medication Alarms',
          description: 'High-importance exact-time medication reminders',
          importance: 5,
          visibility: 1,
          sound: 'alarm.wav',
          vibration: true,
        })
        await LocalNotifications.createChannel({
          id: 'smartassist_messages',
          name: 'Voice Messages',
          description: 'Audio notes from caretakers and patients',
          importance: 3,
          visibility: 1,
        })
        await LocalNotifications.createChannel({
          id: 'smartassist_background',
          name: 'Background Location Sharing',
          description: 'Ongoing notification while live safety tracking is active',
          importance: 2,
          visibility: 0,
        })
        await LocalNotifications.registerActionTypes({
          types: [
            {
              id: 'MEDICATION_REMINDER',
              actions: [
                { id: 'TAKEN', title: 'Taken', foreground: true },
                { id: 'SNOOZE', title: 'Remind Me Later', foreground: false },
              ],
            },
            {
              id: 'MEDICATION_ALARM',
              actions: [
                { id: 'TAKEN', title: 'Taken', foreground: true },
                { id: 'SNOOZE', title: 'Remind Later', foreground: false },
              ],
            },
          ],
        })
        return true
      } catch (err) {
        console.warn('Could not create notification channels on web/mock platform:', err)
        return false
      }
    },
    async checkPermission() {
      try {
        const res = await LocalNotifications.checkPermissions()
        return res.display === 'granted' ? 'granted' : 'denied'
      } catch {
        return 'denied'
      }
    },
    async requestPermission() {
      try {
        const res = await LocalNotifications.requestPermissions()
        return res.display === 'granted' ? 'granted' : 'denied'
      } catch {
        return 'denied'
      }
    },
    async scheduleLocal({ id, title, body, scheduleAt, sound = 'alarm.wav', channelId = 'smartassist_medications', actionTypeId = 'MEDICATION_ALARM', extra = {} }) {
      try {
        const notificationId = typeof id === 'number' ? id : Math.abs(hashCode(String(id)))
        const atDate = scheduleAt ? new Date(scheduleAt) : new Date(Date.now() + 1000)
        await LocalNotifications.schedule({
          notifications: [
            {
              id: notificationId,
              title,
              body,
              schedule: { at: atDate, allowWhileIdle: true },
              sound,
              channelId,
              extra,
              smallIcon: 'ic_stat_smartassist',
              actionTypeId,
            },
          ],
        })
        return notificationId
      } catch (err) {
        console.error('LocalNotifications.schedule failed:', err)
        return null
      }
    },
    async cancelLocal(id) {
      try {
        const notificationId = typeof id === 'number' ? id : Math.abs(hashCode(String(id)))
        await LocalNotifications.cancel({ notifications: [{ id: notificationId }] })
        return true
      } catch {
        return false
      }
    },
    onAction(callback) {
      const listener = LocalNotifications.addListener('localNotificationActionPerformed', (action) => {
        callback(action)
      })
      return () => listener.then((l) => l.remove())
    },
    async pushRegister(authToken) {
      try {
        let perm = await PushNotifications.checkPermissions()
        if (perm.receive !== 'granted') {
          perm = await PushNotifications.requestPermissions()
        }
        if (perm.receive === 'granted') {
          // Listen for registration token
          PushNotifications.addListener('registration', async (token) => {
            if (token && token.value) {
              try {
                const { apiFetch } = await import('../lib/api')
                await apiFetch('/api/devices/register', {
                  method: 'POST',
                  token: authToken,
                  body: { token: token.value, platform: 'android' },
                })
              } catch (err) {
                console.warn('Failed to upload device push token to backend:', err)
              }
            }
          })
          await PushNotifications.register()
          return { status: 'registered' }
        }
        return { status: 'denied' }
      } catch (err) {
        return { status: 'unavailable', error: err.message || 'Firebase not configured' }
      }
    },
    onPushNotification(callback) {
      const l1 = PushNotifications.addListener('pushNotificationReceived', callback)
      const l2 = PushNotifications.addListener('pushNotificationActionPerformed', callback)
      return () => {
        l1.then((l) => l.remove())
        l2.then((l) => l.remove())
      }
    },
  }

  voiceRecorder = {
    async getPermissionState() {
      try {
        const cap = await VoiceRecorder.canDeviceVoiceRecord()
        if (!cap?.value) {
          return { state: 'unsupported', reason: 'Device microphone hardware is unavailable.' }
        }
        const perm = await VoiceRecorder.hasAudioRecordingPermission()
        if (perm?.value) {
          return { state: 'granted' }
        }
        const askedCount = await getMicAskedCount()
        if (askedCount >= 2) {
          return {
            state: 'permanently-denied',
            reason: 'Microphone permission was denied. Enable it in Android App Settings.',
          }
        }
        if (askedCount === 1) {
          return { state: 'denied', reason: 'Microphone permission was denied. Tap to allow.' }
        }
        return { state: 'not-yet-asked', reason: 'Microphone access is needed to send voice notes.' }
      } catch (err) {
        const mapped = classifyRecorderError(err)
        return { state: mapped.code === 'UNSUPPORTED' ? 'unsupported' : 'error', reason: mapped.message }
      }
    },
    async requestPermission() {
      try {
        const cap = await VoiceRecorder.canDeviceVoiceRecord()
        if (!cap?.value) {
          return { granted: false, state: 'unsupported', reason: 'Device microphone hardware is unavailable.' }
        }
        const current = await VoiceRecorder.hasAudioRecordingPermission()
        if (current?.value) {
          return { granted: true, state: 'granted' }
        }
        const prevCount = await getMicAskedCount()
        const nextCount = prevCount + 1
        await setMicAskedCount(nextCount)
        const res = await VoiceRecorder.requestAudioRecordingPermission()
        if (res?.value) {
          return { granted: true, state: 'granted' }
        }
        if (nextCount >= 2) {
          return {
            granted: false,
            state: 'permanently-denied',
            reason: 'Microphone permission is blocked. Open Android Settings to enable Microphone.',
          }
        }
        return { granted: false, state: 'denied', reason: 'Microphone permission denied.' }
      } catch (err) {
        const mapped = classifyRecorderError(err)
        return { granted: false, state: 'error', reason: mapped.message }
      }
    },
    async openSettings() {
      try {
        await NativeSettings.openAndroid({ option: AndroidSettings.ApplicationDetails })
        return true
      } catch (err) {
        console.warn('Could not open Android app settings:', err)
        return false
      }
    },
    async startRecording() {
      const cap = await VoiceRecorder.canDeviceVoiceRecord()
      if (!cap?.value) {
        const err = new Error('Voice recording is not supported on this device hardware.')
        err.code = 'UNSUPPORTED'
        throw err
      }
      const perm = await VoiceRecorder.hasAudioRecordingPermission()
      let deniedReq = null
      if (!perm?.value) {
        const req = await this.requestPermission()
        if (!req.granted) {
          deniedReq = req
        }
      }
      try {
        await VoiceRecorder.startRecording()
        return { recording: true }
      } catch (err) {
        const mapped = classifyRecorderError(err)
        if (mapped.code === 'PERMISSION_DENIED' && deniedReq) {
          const deniedErr = new Error(deniedReq.reason || mapped.message)
          deniedErr.code = deniedReq.state === 'permanently-denied' ? 'PERMANENTLY_DENIED' : 'PERMISSION_DENIED'
          deniedErr.permissionState = deniedReq.state
          throw deniedErr
        }
        const wrapped = new Error(mapped.message)
        wrapped.code = mapped.code
        throw wrapped
      }
    },
    async stopRecording() {
      try {
        const res = await VoiceRecorder.stopRecording()
        const value = res?.value || {}
        const mimeType = value.mimeType || 'audio/aac'
        const durationSeconds = Math.max(0.5, Number(value.msDuration || 1000) / 1000)
        const blob = base64ToBlob(value.recordDataBase64, mimeType)
        return { blob, durationSeconds, mimeType }
      } catch (err) {
        const mapped = classifyRecorderError(err)
        const wrapped = new Error(mapped.message)
        wrapped.code = mapped.code
        throw wrapped
      }
    },
  }

  openExternal = {
    async openUrl(url) {
      await Browser.open({ url })
    },
    async openDirections(latitude, longitude) {
      const url = `https://www.google.com/maps/dir/?api=1&destination=${latitude},${longitude}`
      await Browser.open({ url })
    },
    async callNumber(phone) {
      window.location.href = `tel:${encodeURIComponent(phone)}`
    },
  }

  share = {
    async share({ title, text, url }) {
      try {
        await Share.share({ title, text, url, dialogTitle: title })
        return true
      } catch {
        return false
      }
    },
  }

  haptics = {
    async impact(style = 'MEDIUM') {
      try {
        const s = style === 'HEAVY' ? ImpactStyle.Heavy : style === 'LIGHT' ? ImpactStyle.Light : ImpactStyle.Medium
        await Haptics.impact({ style: s })
      } catch {
        // ignore
      }
    },
    async vibrate(durationMs = 200) {
      try {
        await Haptics.vibrate({ duration: durationMs })
      } catch {
        // ignore
      }
    },
    async notification(type = 'SUCCESS') {
      try {
        const t =
          type === 'ERROR'
            ? NotificationType.Error
            : type === 'WARNING'
              ? NotificationType.Warning
              : NotificationType.Success
        await Haptics.notification({ type: t })
      } catch {
        // ignore
      }
    },
  }

  network = {
    async getStatus() {
      try {
        const status = await Network.getStatus()
        return {
          connected: status.connected,
          connectionType: status.connectionType,
        }
      } catch {
        return { connected: true, connectionType: 'unknown' }
      }
    },
    onNetworkChange(callback) {
      const listener = Network.addListener('networkStatusChange', (status) => {
        callback({ connected: status.connected, connectionType: status.connectionType })
      })
      return () => listener.then((l) => l.remove())
    },
  }

  appLifecycle = {
    onBackButton(callback) {
      const listener = App.addListener('backButton', (data) => {
        callback(data)
      })
      return () => listener.then((l) => l.remove())
    },
    onPause(callback) {
      const listener = App.addListener('appStateChange', (state) => {
        if (!state.isActive) callback()
      })
      return () => listener.then((l) => l.remove())
    },
    onResume(callback) {
      const listener = App.addListener('appStateChange', (state) => {
        if (state.isActive) callback()
      })
      return () => listener.then((l) => l.remove())
    },
    exitApp() {
      App.exitApp()
    },
  }

  statusBar = {
    async setStyle(style = 'DARK') {
      try {
        await StatusBar.setStyle({ style: style === 'LIGHT' ? Style.Light : Style.Dark })
      } catch {
        // ignore
      }
    },
    async setBackgroundColor(color = '#0d9488') {
      try {
        await StatusBar.setBackgroundColor({ color })
      } catch {
        // ignore
      }
    },
  }

  splashScreen = {
    async hide() {
      try {
        await SplashScreen.hide()
      } catch {
        // ignore
      }
    },
    async show() {
      try {
        await SplashScreen.show({ autoHide: false })
      } catch {
        // ignore
      }
    },
  }
}

function hashCode(str) {
  let hash = 0
  for (let i = 0; i < str.length; i++) {
    hash = (hash << 5) - hash + str.charCodeAt(i)
    hash |= 0
  }
  return hash
}

export const nativePlatform = new NativePlatform()
