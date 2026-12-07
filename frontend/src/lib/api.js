import { readStoredAuthToken, clearStoredAuthToken } from './authToken';
import { prepareRequestInit } from './requestSerializer';
import { platform } from '../platform';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');
export const API_FALLBACK_URLS = (import.meta.env.VITE_API_FALLBACK_URLS || '')
  .split(',')
  .map((u) => u.trim().replace(/\/+$/, ''))
  .filter((u) => u.startsWith('https://'));
export const REMOTE_CONFIG_URL = (import.meta.env.VITE_REMOTE_CONFIG_URL || '').trim();

const ALLOW_DEBUG_SERVER_SWITCH =
  Boolean(import.meta.env.DEV) && import.meta.env.VITE_ENABLE_DEBUG_SERVER_SWITCH === 'true';

const OFFLINE_CACHE_KEY = 'smartassist_offline_read_cache_v1';

// In-memory cache for active API base URL
let _activeApiBaseUrl = API_BASE_URL;
let _isBaseUrlInitialized = false;
const _offlineResponseCache = new Map();

function loadPersistedOfflineCache() {
  try {
    const raw = localStorage.getItem(OFFLINE_CACHE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object') {
      Object.entries(parsed).forEach(([k, v]) => _offlineResponseCache.set(k, v));
    }
  } catch {
    // ignore storage parse failures
  }
}

function persistOfflineCacheEntry(endpoint, data) {
  const entry = { data, cachedAt: new Date().toISOString() };
  _offlineResponseCache.set(endpoint, entry);
  try {
    const obj = {};
    let count = 0;
    for (const [k, v] of _offlineResponseCache.entries()) {
      obj[k] = v;
      count += 1;
      if (count >= 60) break;
    }
    localStorage.setItem(OFFLINE_CACHE_KEY, JSON.stringify(obj));
  } catch {
    // ignore quota errors
  }
}

loadPersistedOfflineCache();

async function fetchRemoteConfigBaseUrl() {
  if (!REMOTE_CONFIG_URL || !REMOTE_CONFIG_URL.startsWith('https://')) return '';
  try {
    const controller = new AbortController();
    const tid = setTimeout(() => controller.abort(), 4000);
    const res = await fetch(REMOTE_CONFIG_URL, {
      method: 'GET',
      signal: controller.signal,
      headers: { Accept: 'application/json' },
    });
    clearTimeout(tid);
    if (!res.ok) return '';
    const json = await res.json();
    const candidate = String(json?.apiBaseUrl || json?.api_base_url || '').trim().replace(/\/+$/, '');
    if (candidate.startsWith('https://')) return candidate;
  } catch {
    // remote config optional
  }
  return '';
}

export async function initApiBaseUrl() {
  if (_isBaseUrlInitialized) return _activeApiBaseUrl;

  if (ALLOW_DEBUG_SERVER_SWITCH) {
    try {
      const customUrl = await platform.preferences.get('custom_server_url');
      if (customUrl && typeof customUrl === 'string' && customUrl.trim()) {
        _activeApiBaseUrl = customUrl.trim().replace(/\/+$/, '');
      }
    } catch (err) {
      console.warn('Could not read debug custom_server_url:', err?.message);
    }
  } else {
    const remoteUrl = await fetchRemoteConfigBaseUrl();
    if (remoteUrl) {
      _activeApiBaseUrl = remoteUrl;
    } else if (API_BASE_URL) {
      _activeApiBaseUrl = API_BASE_URL;
    } else if (API_FALLBACK_URLS.length > 0) {
      _activeApiBaseUrl = API_FALLBACK_URLS[0];
    }
  }

  _isBaseUrlInitialized = true;
  return _activeApiBaseUrl;
}

export function getActiveApiBaseUrl() {
  if (_activeApiBaseUrl) return _activeApiBaseUrl;
  if (API_BASE_URL) return API_BASE_URL;
  if (API_FALLBACK_URLS.length > 0) return API_FALLBACK_URLS[0];
  return '';
}

export async function setActiveApiBaseUrl(url) {
  if (!ALLOW_DEBUG_SERVER_SWITCH) {
    throw new Error('Runtime server switching is disabled in release builds.');
  }
  const normalized = (url || '').trim().replace(/\/+$/, '');
  _activeApiBaseUrl = normalized;
  _isBaseUrlInitialized = true;
  await platform.preferences.set('custom_server_url', normalized);
  return normalized;
}

function getOrderedCandidateBaseUrls() {
  const candidates = [];
  const primary = getActiveApiBaseUrl();
  if (primary) candidates.push(primary);
  for (const fb of API_FALLBACK_URLS) {
    if (fb && !candidates.includes(fb)) candidates.push(fb);
  }
  if (candidates.length === 0) candidates.push('');
  return candidates;
}

export async function checkBackendHealth(timeoutMs = 5000) {
  const baseUrl = getActiveApiBaseUrl();
  const healthUrl = baseUrl ? `${baseUrl}/health` : '/health';
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch(healthUrl, {
      method: 'GET',
      signal: controller.signal,
      headers: { Accept: 'application/json' },
    });
    clearTimeout(timeoutId);
    const contentType = resp.headers?.get?.('content-type') || '';
    if (resp.ok && contentType.includes('text/html')) {
      return { ok: false, captivePortal: true };
    }
    return { ok: resp.ok, captivePortal: false };
  } catch {
    clearTimeout(timeoutId);
    return { ok: false, captivePortal: false };
  }
}

export async function wakeBackendWithBackoff(maxAttempts = 3) {
  const delays = [500, 1200, 2500];
  for (let i = 0; i < maxAttempts; i += 1) {
    const res = await checkBackendHealth(5000);
    if (res.ok || res.captivePortal) return res;
    if (i < maxAttempts - 1) {
      await new Promise((r) => setTimeout(r, delays[i] || 2000));
    }
  }
  return { ok: false, captivePortal: false };
}

function formatDetailError(detail, status, method, endpoint) {
  if (status === 405) {
    if (import.meta.env.DEV) {
      return `Server returned 405 on ${method} ${endpoint}. Check route method or endpoint path.`;
    }
    return 'This action is currently unavailable. Please refresh or update the app.';
  }

  if (typeof detail === 'string') {
    if (detail.includes('JSON decode error') || detail.includes('Input should be')) {
      return 'Invalid data submitted. Please review your input and try again.';
    }
    return detail;
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    if (first && first.msg) {
      if (String(first.msg).includes('JSON decode error')) {
        return 'Invalid data submitted. Please check your entries.';
      }
      return first.msg;
    }
  }

  if (status >= 500) {
    return 'Server error, please try again.';
  }

  return `Request failed with status ${status}`;
}

function buildRequestUrl(endpoint, baseOverride = null) {
  const baseUrl = baseOverride !== null ? baseOverride : getActiveApiBaseUrl();
  return endpoint.startsWith('http')
    ? endpoint
    : `${baseUrl}${endpoint.startsWith('/') ? '' : '/'}${endpoint}`;
}

async function performAuthorizedFetch(endpoint, options = {}, { allowOfflineCache = false } = {}) {
  const customToken = options.token;
  const token = customToken !== undefined ? customToken : readStoredAuthToken();
  const config = prepareRequestInit(options, { token });
  const method = config.method;
  const isIdempotent = method === 'GET' || method === 'HEAD';
  const timeoutMs = options.timeoutMs || 10000;
  const candidates = endpoint.startsWith('http') ? [null] : getOrderedCandidateBaseUrls();

  const executeFetch = async (baseUrl) => {
    const url = buildRequestUrl(endpoint, baseUrl);
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await fetch(url, { ...config, signal: controller.signal });
      clearTimeout(timeoutId);
      return resp;
    } catch (err) {
      clearTimeout(timeoutId);
      throw err;
    }
  };

  let response = null;
  let lastNetworkError = null;
  const retryDelays = isIdempotent ? [500, 1200] : [0];

  for (const base of candidates) {
    for (let attempt = 0; attempt < retryDelays.length; attempt += 1) {
      try {
        const resp = await executeFetch(base);
        const ct = resp.headers?.get?.('content-type') || '';
        if (resp.ok && ct.includes('text/html') && !endpoint.endsWith('.html')) {
          const portalErr = new Error('Wi-Fi login required (captive portal detected). Please sign in to the network.');
          portalErr.status = 0;
          portalErr.isNetworkError = true;
          portalErr.isCaptivePortal = true;
          throw portalErr;
        }
        if (isIdempotent && (resp.status === 502 || resp.status === 503 || resp.status === 504) && attempt < retryDelays.length - 1) {
          await new Promise((r) => setTimeout(r, retryDelays[attempt]));
          continue;
        }
        response = resp;
        if (base && base !== _activeApiBaseUrl) {
          _activeApiBaseUrl = base;
        }
        break;
      } catch (err) {
        if (err?.isCaptivePortal) throw err;
        lastNetworkError = err;
        if (isIdempotent && attempt < retryDelays.length - 1) {
          await new Promise((r) => setTimeout(r, retryDelays[attempt]));
        }
      }
    }
    if (response) break;
  }

  if (!response) {
    if (isIdempotent && allowOfflineCache && _offlineResponseCache.has(endpoint)) {
      const cached = _offlineResponseCache.get(endpoint);
      const cachedPayload = cached?.data ?? cached;
      if (Array.isArray(cachedPayload)) {
        return { cachedData: cachedPayload };
      }
      return {
        cachedData: {
          ...cachedPayload,
          _isOfflineCache: true,
          _cachedAt: cached?.cachedAt || null,
        },
      };
    }
    const error = new Error('Connecting to SmartAssist failed — please check your internet connection.');
    error.status = 0;
    error.isNetworkError = true;
    error.cause = lastNetworkError;
    throw error;
  }

  if (response.status === 401) {
    if (!customToken) {
      clearStoredAuthToken();
    }
    const isAuthEndpoint =
      endpoint.includes('/api/auth/login') ||
      endpoint.includes('/api/auth/patient/login') ||
      endpoint.includes('/api/auth/admin/login') ||
      endpoint.includes('/api/auth/register');
    const error = new Error(
      isAuthEndpoint ? 'Wrong email or password.' : 'Session expired. Please log in again.'
    );
    error.status = 401;
    throw error;
  }

  if (!response.ok) {
    let detail = null;
    try {
      const body = await response.json();
      detail = body?.detail;
    } catch {
      // Non-JSON error body
    }

    if (response.status >= 500) {
      const error = new Error('Server error, please try again.');
      error.status = response.status;
      throw error;
    }

    const message = formatDetailError(detail, response.status, method, endpoint);
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return { response };
}

export async function apiFetch(endpoint, options = {}) {
  const isGet = !options.method || String(options.method).toUpperCase() === 'GET';
  const allowOfflineCache = options.allowOfflineCache !== undefined ? options.allowOfflineCache : isGet;

  const { response, cachedData } = await performAuthorizedFetch(endpoint, options, {
    allowOfflineCache,
  });
  if (cachedData !== undefined) return cachedData;

  if (response.status === 204) {
    return null;
  }

  const data = await response.json();
  if (isGet && allowOfflineCache) {
    persistOfflineCacheEntry(endpoint, data);
  }
  return data;
}

export async function apiFetchBlob(endpoint, options = {}) {
  const { response } = await performAuthorizedFetch(endpoint, options, {
    allowOfflineCache: false,
  });
  return response.blob();
}
