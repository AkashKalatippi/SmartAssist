/**
 * Pure request header & body serializer shared by apiFetch / apiFetchBlob and backend contract tests.
 * Zero Vite/Capacitor dependencies so it runs identically in browsers and plain Node.js.
 */

function isBinaryOrSpecialBody(body) {
  if (typeof FormData !== 'undefined' && body instanceof FormData) return true
  if (typeof Blob !== 'undefined' && body instanceof Blob) return true
  if (typeof URLSearchParams !== 'undefined' && body instanceof URLSearchParams) return true
  if (body instanceof ArrayBuffer || ArrayBuffer.isView(body)) return true
  if (typeof ReadableStream !== 'undefined' && body instanceof ReadableStream) return true
  return false
}

/**
 * Prepares a normalized fetch RequestInit object:
 * - Attaches Authorization Bearer token when provided.
 * - Serializes plain JS objects/arrays via JSON.stringify and sets Content-Type: application/json.
 * - Leaves pre-stringified strings, FormData, Blob, URLSearchParams, and binary buffers untouched.
 * - Never injects Content-Type when there is no body.
 */
export function prepareRequestInit(options = {}, { token = null } = {}) {
  const headers = new Headers(options.headers || {})
  const method = (options.method || 'GET').toUpperCase()

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  // Expose non-enumerable Authorization property for callers/assertions reading headers.Authorization directly
  if (headers.has('Authorization')) {
    Object.defineProperty(headers, 'Authorization', {
      get: () => headers.get('Authorization'),
      enumerable: false,
      configurable: true,
    })
  }

  const rawBody = options.body
  let preparedBody = undefined

  if (rawBody !== undefined && rawBody !== null) {
    if (isBinaryOrSpecialBody(rawBody)) {
      preparedBody = rawBody
    } else if (typeof rawBody === 'string') {
      preparedBody = rawBody
      if (!headers.has('Content-Type')) {
        headers.set('Content-Type', 'application/json')
      }
    } else {
      preparedBody = JSON.stringify(rawBody)
      if (!headers.has('Content-Type')) {
        headers.set('Content-Type', 'application/json')
      }
    }
  }

  const config = {
    ...options,
    method,
    headers,
  }
  if (preparedBody !== undefined) {
    config.body = preparedBody
  } else {
    delete config.body
  }

  delete config.token
  delete config.timeoutMs
  delete config.allowOfflineCache

  return config
}
