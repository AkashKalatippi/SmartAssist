/**
 * Unified Platform Abstraction Entrypoint.
 * Automatically resolves to NativePlatform on Android/iOS Capacitor containers,
 * or WebPlatform on standard web browsers.
 */

import { Capacitor } from '@capacitor/core'
import { webPlatform } from './web'
import { nativePlatform } from './native'

export const isNative = Capacitor.isNativePlatform()
export const isWeb = !isNative

export const platform = isNative ? nativePlatform : webPlatform

export default platform
