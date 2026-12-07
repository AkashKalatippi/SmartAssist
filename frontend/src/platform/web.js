/**
 * Web Platform Implementation for SmartAssist.
 * Uses standard browser APIs (sessionStorage, localStorage, navigator.geolocation,
 * navigator.getBattery, MediaRecorder, Notification).
 */

class WebPlatform {
  isNative = false
  platformName = 'web'

  secureStorage = {
    async get(key) {
      try {
        return sessionStorage.getItem(key)
      } catch {
        return null
      }
    },
    async set(key, value) {
      try {
        sessionStorage.setItem(key, String(value))
      } catch (err) {
        console.warn('Web secureStorage.set failed:', err)
      }
    },
    async remove(key) {
      try {
        sessionStorage.removeItem(key)
      } catch {
        // ignore
      }
    },
    async clear() {
      try {
        sessionStorage.clear()
      } catch {
        // ignore
      }
    },
  }

  preferences = {
    async get(key, defaultValue = null) {
      try {
        const val = localStorage.getItem(key)
        if (val === null) return defaultValue
        return JSON.parse(val)
      } catch {
        return defaultValue
      }
    },
    async set(key, value) {
      try {
        localStorage.setItem(key, JSON.stringify(value))
      } catch (err) {
        console.warn('Web preferences.set failed:', err)
      }
    },
    async remove(key) {
      try {
        localStorage.removeItem(key)
      } catch {
        // ignore
      }
    },
    async clear() {
      try {
        localStorage.clear()
      } catch {
        // ignore
      }
    },
  }

  geolocation = {
    async getCurrentPosition(options = {}) {
      if (!('geolocation' in navigator)) {
        throw new Error('Geolocation is not supported by your browser.')
      }
      return new Promise((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(
          (pos) => {
            resolve({
              latitude: pos.coords.latitude,
              longitude: pos.coords.longitude,
              accuracy: pos.coords.accuracy,
              altitude: pos.coords.altitude,
              speed: pos.coords.speed,
              heading: pos.coords.heading,
              timestamp: pos.timestamp || Date.now(),
            })
          },
          (err) => reject(err),
          { enableHighAccuracy: true, timeout: 15000, maximumAge: 0, ...options }
        )
      })
    },
    watchPosition(successCb, errorCb, options = {}) {
      if (!('geolocation' in navigator)) {
        if (errorCb) errorCb(new Error('Geolocation not supported'))
        return null
      }
      return navigator.geolocation.watchPosition(
        (pos) => {
          successCb({
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
            accuracy: pos.coords.accuracy,
            altitude: pos.coords.altitude,
            speed: pos.coords.speed,
            heading: pos.coords.heading,
            timestamp: pos.timestamp || Date.now(),
          })
        },
        errorCb,
        { enableHighAccuracy: true, timeout: 20000, maximumAge: 5000, ...options }
      )
    },
    clearWatch(watchId) {
      if (watchId !== null && 'geolocation' in navigator) {
        navigator.geolocation.clearWatch(watchId)
      }
    },
    _bgWatchId: null,
    async startBackgroundTracking(optionsOrCallback = {}, maybeCallback) {
      let options = {}
      let callback = maybeCallback
      if (typeof optionsOrCallback === 'function') {
        callback = optionsOrCallback
      } else if (optionsOrCallback && typeof optionsOrCallback === 'object') {
        options = optionsOrCallback
      }

      if (this._bgWatchId !== null) {
        this.clearWatch(this._bgWatchId)
        this._bgWatchId = null
      }

      if (typeof callback === 'function') {
        this._bgWatchId = this.watchPosition(
          callback,
          (err) => console.warn('Web BG watch error:', err),
          options
        )
      }
      return { isTracking: true, mode: 'foreground-web-fallback' }
    },
    async stopBackgroundTracking() {
      if (this._bgWatchId !== null) {
        this.clearWatch(this._bgWatchId)
        this._bgWatchId = null
      }
      return { isTracking: false }
    },
  }

  battery = {
    async getInfo() {
      if (typeof navigator !== 'undefined' && 'getBattery' in navigator) {
        try {
          const b = await navigator.getBattery()
          return {
            level: b.level !== undefined ? Math.round(b.level * 100) : null,
            fraction: b.level !== undefined ? b.level : null,
            isCharging: Boolean(b.charging),
            isSupported: true,
          }
        } catch {
          // getBattery rejected or blocked
        }
      }
      return {
        level: null,
        fraction: null,
        isCharging: null,
        isSupported: false,
      }
    },
  }

  notifications = {
    async checkPermission() {
      if (typeof Notification !== 'undefined') {
        return Notification.permission
      }
      return 'denied'
    },
    async requestPermission() {
      if (typeof Notification !== 'undefined') {
        return await Notification.requestPermission()
      }
      return 'denied'
    },
    async scheduleLocal({ id, title, body, scheduleAt }) {
      if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
        const delay = scheduleAt ? Math.max(0, new Date(scheduleAt).getTime() - Date.now()) : 0
        if (delay === 0) {
          return new Notification(title, { body, icon: '/favicon.ico', tag: String(id) })
        }
        setTimeout(() => {
          new Notification(title, { body, icon: '/favicon.ico', tag: String(id) })
        }, delay)
      }
      return null
    },
    async cancelLocal() {
      // Browsers do not support cancellation of pending timeouts without handle
      return true
    },
    onAction(_callback) {
      // Web notification click handler
      return () => {}
    },
    async pushRegister() {
      return { token: null, status: 'unsupported-on-web-fallback' }
    },
    onPushNotification() {
      return () => {}
    },
  }

  voiceRecorder = {
    _mediaRecorder: null,
    _audioChunks: [],
    _startTime: 0,
    async getPermissionState() {
      if (typeof navigator === 'undefined' || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        return { state: 'unsupported', reason: 'Microphone recording is not supported in this browser.' }
      }
      if (navigator.permissions && typeof navigator.permissions.query === 'function') {
        try {
          const status = await navigator.permissions.query({ name: 'microphone' })
          if (status.state === 'granted') return { state: 'granted' }
          if (status.state === 'denied') {
            return { state: 'permanently-denied', reason: 'Microphone access is blocked in browser settings.' }
          }
          return { state: 'not-yet-asked', reason: 'Microphone access is needed to record voice notes.' }
        } catch {
          return { state: 'not-yet-asked' }
        }
      }
      return { state: 'not-yet-asked' }
    },
    async requestPermission() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        return { granted: false, state: 'unsupported', reason: 'Microphone recording is not supported in this browser.' }
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        stream.getTracks().forEach((t) => t.stop())
        return { granted: true, state: 'granted' }
      } catch (err) {
        if (err?.name === 'NotAllowedError' || err?.name === 'PermissionDeniedError') {
          return { granted: false, state: 'permanently-denied', reason: 'Microphone permission was denied in browser.' }
        }
        if (err?.name === 'NotFoundError' || err?.name === 'DevicesNotFoundError') {
          return { granted: false, state: 'unsupported', reason: 'No microphone device found.' }
        }
        if (err?.name === 'NotReadableError' || err?.name === 'TrackStartError') {
          return { granted: false, state: 'error', reason: 'Microphone is busy or used by another application.' }
        }
        return { granted: false, state: 'error', reason: err?.message || 'Could not access microphone.' }
      }
    },
    async openSettings() {
      return false
    },
    async startRecording() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        const err = new Error('Microphone recording is not supported in this browser.')
        err.code = 'UNSUPPORTED'
        throw err
      }
      let stream
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      } catch (err) {
        if (err?.name === 'NotAllowedError' || err?.name === 'PermissionDeniedError') {
          const e = new Error('Microphone permission denied. Please allow microphone access in browser settings.')
          e.code = 'PERMISSION_DENIED'
          throw e
        }
        if (err?.name === 'NotFoundError') {
          const e = new Error('No microphone hardware found on this device.')
          e.code = 'UNSUPPORTED'
          throw e
        }
        if (err?.name === 'NotReadableError' || err?.name === 'TrackStartError') {
          const e = new Error('Microphone is currently busy in another app.')
          e.code = 'HARDWARE_BUSY'
          throw e
        }
        throw err
      }
      this._audioChunks = []
      this._startTime = Date.now()
      const mimeType =
        typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported('audio/webm')
          ? 'audio/webm'
          : typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported('audio/ogg; codecs=opus')
            ? 'audio/ogg; codecs=opus'
            : 'audio/mp4'
      this._mediaRecorder = new MediaRecorder(stream, { mimeType })
      this._mediaRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) this._audioChunks.push(e.data)
      }
      this._mediaRecorder.start(250)
      return { recording: true }
    },
    async stopRecording() {
      return new Promise((resolve, reject) => {
        if (!this._mediaRecorder) {
          return reject(new Error('No active recorder to stop'))
        }
        this._mediaRecorder.onstop = () => {
          const durationSeconds = Math.max(0.5, (Date.now() - this._startTime) / 1000)
          const mimeType = this._mediaRecorder.mimeType || 'audio/webm'
          const blob = new Blob(this._audioChunks, { type: mimeType })
          // Stop stream tracks
          try {
            this._mediaRecorder.stream.getTracks().forEach((track) => track.stop())
          } catch {
            // ignore
          }
          this._mediaRecorder = null
          this._audioChunks = []
          resolve({ blob, durationSeconds, mimeType })
        }
        this._mediaRecorder.stop()
      })
    },
  }

  openExternal = {
    async openUrl(url) {
      window.open(url, '_blank', 'noopener,noreferrer')
    },
    async openDirections(latitude, longitude) {
      const url = `https://www.google.com/maps/dir/?api=1&destination=${latitude},${longitude}`
      window.open(url, '_blank', 'noopener,noreferrer')
    },
    async callNumber(phone) {
      window.location.href = `tel:${encodeURIComponent(phone)}`
    },
  }

  share = {
    async share({ title, text, url }) {
      if (navigator.share) {
        try {
          await navigator.share({ title, text, url })
          return true
        } catch {
          // Share was cancelled or rejected
          return false
        }
      }
      if (url && navigator.clipboard) {
        await navigator.clipboard.writeText(url)
        return true
      }
      return false
    },
  }

  haptics = {
    async impact() {
      if (navigator.vibrate) navigator.vibrate(20)
    },
    async vibrate(durationMs = 200) {
      if (navigator.vibrate) navigator.vibrate(durationMs)
    },
    async notification() {
      if (navigator.vibrate) navigator.vibrate([100, 50, 100])
    },
  }

  network = {
    async getStatus() {
      return {
        connected: typeof navigator !== 'undefined' ? navigator.onLine : true,
        connectionType: 'unknown',
      }
    },
    onNetworkChange(callback) {
      const handleOnline = () => callback({ connected: true, connectionType: 'unknown' })
      const handleOffline = () => callback({ connected: false, connectionType: 'none' })
      window.addEventListener('online', handleOnline)
      window.addEventListener('offline', handleOffline)
      return () => {
        window.removeEventListener('online', handleOnline)
        window.removeEventListener('offline', handleOffline)
      }
    },
  }

  appLifecycle = {
    onBackButton() {
      // In web browser, browser handles back via standard popstate
      return () => {}
    },
    onPause(callback) {
      const handleVisibility = () => {
        if (document.hidden) callback()
      }
      document.addEventListener('visibilitychange', handleVisibility)
      return () => document.removeEventListener('visibilitychange', handleVisibility)
    },
    onResume(callback) {
      const handleVisibility = () => {
        if (!document.hidden) callback()
      }
      document.addEventListener('visibilitychange', handleVisibility)
      return () => document.removeEventListener('visibilitychange', handleVisibility)
    },
    exitApp() {
      // Cannot programmatically close web browser tabs
    },
  }

  statusBar = {
    async setStyle() {},
    async setBackgroundColor(color) {
      let meta = document.querySelector('meta[name="theme-color"]')
      if (!meta) {
        meta = document.createElement('meta')
        meta.name = 'theme-color'
        document.head.appendChild(meta)
      }
      meta.content = color
    },
  }

  splashScreen = {
    async hide() {},
    async show() {},
  }
}

export const webPlatform = new WebPlatform()
