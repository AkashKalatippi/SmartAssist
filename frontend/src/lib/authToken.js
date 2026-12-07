import { platform, isNative } from '../platform'

const AUTH_TOKEN_STORAGE_KEY = 'caregiverAuthToken'
const PATIENT_TOKEN_STORAGE_KEY = 'patientAuthToken'
const ADMIN_TOKEN_STORAGE_KEY = 'adminAuthToken'

// In-memory cache for instant synchronous access across React component lifecycle
let cachedCaregiverToken = null
let cachedPatientToken = null
let cachedAdminToken = null
let isHydrated = false

// Initial hydration from platform storage
export async function initAuthTokens() {
  if (isHydrated) {
    return {
      caregiverToken: cachedCaregiverToken,
      patientToken: cachedPatientToken,
      adminToken: cachedAdminToken,
    }
  }
  try {
    const [cgToken, ptToken, admToken] = await Promise.all([
      platform.secureStorage.get(AUTH_TOKEN_STORAGE_KEY),
      platform.secureStorage.get(PATIENT_TOKEN_STORAGE_KEY),
      platform.secureStorage.get(ADMIN_TOKEN_STORAGE_KEY),
    ])
    cachedCaregiverToken = cgToken || null
    cachedPatientToken = ptToken || null
    cachedAdminToken = admToken || null
    isHydrated = true
  } catch (err) {
    console.warn('Failed to hydrate auth tokens from platform storage:', err)
  }
  return {
    caregiverToken: cachedCaregiverToken,
    patientToken: cachedPatientToken,
    adminToken: cachedAdminToken,
  }
}

export function storeAuthToken(token) {
  cachedCaregiverToken = token || null
  if (!isNative) {
    try {
      sessionStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token)
    } catch {
      // sessionStorage unavailable
    }
  }
  // Persist to secure platform storage asynchronously
  platform.secureStorage.set(AUTH_TOKEN_STORAGE_KEY, token).catch((err) => {
    console.error('Failed to store caregiver token in platform secure storage:', err)
  })
}

export function readStoredAuthToken() {
  if (!isNative) {
    try {
      const val = sessionStorage.getItem(AUTH_TOKEN_STORAGE_KEY)
      if (val !== null) return val
    } catch {
      // ignore
    }
  }
  return cachedCaregiverToken
}

export function clearStoredAuthToken() {
  cachedCaregiverToken = null
  if (!isNative) {
    try {
      sessionStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
    } catch {
      // ignore
    }
  }
  platform.secureStorage.remove(AUTH_TOKEN_STORAGE_KEY).catch((err) => {
    console.error('Failed to remove caregiver token from platform storage:', err)
  })
}

export function storePatientToken(token) {
  cachedPatientToken = token || null
  if (!isNative) {
    try {
      sessionStorage.setItem(PATIENT_TOKEN_STORAGE_KEY, token)
    } catch {
      // ignore
    }
  }
  platform.secureStorage.set(PATIENT_TOKEN_STORAGE_KEY, token).catch((err) => {
    console.error('Failed to store patient token in platform secure storage:', err)
  })
}

export function readStoredPatientToken() {
  if (!isNative) {
    try {
      const val = sessionStorage.getItem(PATIENT_TOKEN_STORAGE_KEY)
      if (val !== null) return val
    } catch {
      // ignore
    }
  }
  return cachedPatientToken
}

export function clearStoredPatientToken() {
  cachedPatientToken = null
  if (!isNative) {
    try {
      sessionStorage.removeItem(PATIENT_TOKEN_STORAGE_KEY)
    } catch {
      // ignore
    }
  }
  platform.secureStorage.remove(PATIENT_TOKEN_STORAGE_KEY).catch((err) => {
    console.error('Failed to remove patient token from platform storage:', err)
  })
}

export function storeAdminToken(token) {
  cachedAdminToken = token || null
  if (!isNative) {
    try {
      sessionStorage.setItem(ADMIN_TOKEN_STORAGE_KEY, token)
    } catch {
      // ignore
    }
  }
  platform.secureStorage.set(ADMIN_TOKEN_STORAGE_KEY, token).catch((err) => {
    console.error('Failed to store admin token in platform secure storage:', err)
  })
}

export function readStoredAdminToken() {
  if (!isNative) {
    try {
      const val = sessionStorage.getItem(ADMIN_TOKEN_STORAGE_KEY)
      if (val !== null) return val
    } catch {
      // ignore
    }
  }
  return cachedAdminToken
}

export function clearStoredAdminToken() {
  cachedAdminToken = null
  if (!isNative) {
    try {
      sessionStorage.removeItem(ADMIN_TOKEN_STORAGE_KEY)
    } catch {
      // ignore
    }
  }
  platform.secureStorage.remove(ADMIN_TOKEN_STORAGE_KEY).catch((err) => {
    console.error('Failed to remove admin token from platform storage:', err)
  })
}

// Explicit async helpers for native workflows
export async function getAuthTokenAsync() {
  await initAuthTokens()
  return readStoredAuthToken()
}

export async function getPatientTokenAsync() {
  await initAuthTokens()
  return readStoredPatientToken()
}
