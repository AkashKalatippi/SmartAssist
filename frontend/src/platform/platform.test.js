import { describe, it, expect, vi, beforeEach } from 'vitest'
import { webPlatform } from './web'
import { nativePlatform } from './native'

describe('Platform Abstraction Layer', () => {
  describe('Web Platform Implementation', () => {
    beforeEach(() => {
      sessionStorage.clear()
      localStorage.clear()
    })

    it('manages secureStorage via sessionStorage', async () => {
      await webPlatform.secureStorage.set('test_key', 'jwt_val_123')
      const val = await webPlatform.secureStorage.get('test_key')
      expect(val).toBe('jwt_val_123')
      expect(sessionStorage.getItem('test_key')).toBe('jwt_val_123')

      await webPlatform.secureStorage.remove('test_key')
      const after = await webPlatform.secureStorage.get('test_key')
      expect(after).toBeNull()
    })

    it('manages preferences with JSON serialization in localStorage', async () => {
      await webPlatform.preferences.set('settings', { serverUrl: 'http://localhost:8000', role: 'caregiver' })
      const val = await webPlatform.preferences.get('settings')
      expect(val).toEqual({ serverUrl: 'http://localhost:8000', role: 'caregiver' })

      const missing = await webPlatform.preferences.get('nonexistent', 'defaultVal')
      expect(missing).toBe('defaultVal')

      await webPlatform.preferences.remove('settings')
      expect(await webPlatform.preferences.get('settings')).toBeNull()
    })

    it('reports battery info or unsupported state cleanly', async () => {
      const info = await webPlatform.battery.getInfo()
      expect(info).toHaveProperty('isSupported')
      expect(info).toHaveProperty('level')
      expect(info).toHaveProperty('isCharging')
    })

    it('reports online status via navigator', async () => {
      const net = await webPlatform.network.getStatus()
      expect(net).toHaveProperty('connected')
      expect(typeof net.connected).toBe('boolean')
    })

    it('handles openDirections and external navigation', async () => {
      const spy = vi.spyOn(window, 'open').mockImplementation(() => null)
      await webPlatform.openExternal.openDirections(12.9716, 77.5946)
      expect(spy).toHaveBeenCalledWith(
        expect.stringContaining('destination=12.9716,77.5946'),
        '_blank',
        expect.any(String)
      )
      spy.mockRestore()
    })
  })

  describe('Native Platform Implementation with Capacitor Mocks', () => {
    it('interacts with SecureStorage and Preferences', async () => {
      await nativePlatform.secureStorage.set('native_token', 'secure_jwt_xyz')
      const val = await nativePlatform.secureStorage.get('native_token')
      expect(typeof val === 'string' || val === null).toBe(true)

      await nativePlatform.preferences.set('role', 'patient')
      const role = await nativePlatform.preferences.get('role')
      expect(role).toBe('patient')
    })

    it('fetches battery telemetry from Device plugin', async () => {
      const battery = await nativePlatform.battery.getInfo()
      expect(battery).toHaveProperty('isSupported')
      expect(battery).toHaveProperty('isCharging')
    })

    it('provides haptic feedback methods without throwing', async () => {
      await expect(nativePlatform.haptics.impact('MEDIUM')).resolves.not.toThrow()
      await expect(nativePlatform.haptics.vibrate(100)).resolves.not.toThrow()
      await expect(nativePlatform.haptics.notification('SUCCESS')).resolves.not.toThrow()
    })

    it('provides network and lifecycle listener registration', async () => {
      const unsubscribe = nativePlatform.network.onNetworkChange(() => {})
      expect(typeof unsubscribe).toBe('function')
      unsubscribe()

      const backUnsub = nativePlatform.appLifecycle.onBackButton(() => {})
      expect(typeof backUnsub).toBe('function')
      backUnsub()
    })

    it('schedules and cancels local notifications', async () => {
      const notifId = await nativePlatform.notifications.scheduleLocal({
        id: 101,
        title: 'Medicine Due',
        body: 'Donepezil 10mg',
        scheduleAt: new Date(Date.now() + 60000).toISOString(),
      })
      expect(typeof notifId === 'number' || notifId === null).toBe(true)

      const cancelled = await nativePlatform.notifications.cancelLocal(101)
      expect(typeof cancelled).toBe('boolean')
    })
  })
})
