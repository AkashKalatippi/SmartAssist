/**
 * Central Map Configuration & Geocoding Services
 *
 * OpenStreetMap Tile Usage Policy Notice:
 * OpenStreetMap standard tile servers (tile.openstreetmap.org) are strictly for low-volume,
 * non-commercial development. For high-volume production deployments, configure a commercial
 * provider (such as MapTiler, Stadia Maps, or CARTO) or host a dedicated tile cache by setting
 * VITE_MAP_TILE_URL and VITE_MAP_ATTRIBUTION in frontend/.env.
 *
 * Example production overrides:
 * - MapTiler: https://api.maptiler.com/maps/streets-v2/{z}/{x}/{y}.png?key=YOUR_KEY
 * - Stadia: https://tiles.stadiamaps.com/tiles/alidade_smooth/{z}/{x}/{y}{r}.png
 * - CARTO: https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png
 */

export const DEFAULT_TILE_URL =
  import.meta.env.VITE_MAP_TILE_URL || 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';

export const DEFAULT_ATTRIBUTION =
  import.meta.env.VITE_MAP_ATTRIBUTION ||
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

export const DEFAULT_COUNTRY_CODES =
  import.meta.env.VITE_MAP_COUNTRY_CODES || 'in';

// Nominatim search with rate-limiting and AbortController
let lastSearchTimestamp = 0;

/**
 * Search places using OpenStreetMap Nominatim.
 *
 * @param {string} query
 * @param {AbortSignal} [signal]
 * @param {string} [countryCodes='in']
 * @returns {Promise<Array<{lat: string, lon: string, display_name: string, name: string}>>}
 */
export async function searchAddress(query, signal, countryCodes = DEFAULT_COUNTRY_CODES) {
  if (!query || !query.trim()) return [];

  const now = Date.now();
  // Enforce at least 500ms between calls
  if (now - lastSearchTimestamp < 500) {
    await new Promise((r) => setTimeout(r, 500 - (now - lastSearchTimestamp)));
  }
  lastSearchTimestamp = Date.now();

  const params = new URLSearchParams({
    format: 'jsonv2',
    addressdetails: '1',
    limit: '6',
    q: query.trim(),
  });

  if (countryCodes) {
    params.set('countrycodes', countryCodes);
  }

  const url = `https://nominatim.openstreetmap.org/search?${params.toString()}`;

  const res = await fetch(url, {
    signal,
    headers: {
      'Accept': 'application/json',
      'User-Agent': 'SmartLostPersonAssistanceSystem/2.0 (caregiver-dashboard)',
    },
  });

  if (!res.ok) {
    throw new Error(`Geocoding server responded with HTTP ${res.status}`);
  }

  const data = await res.json();
  return Array.isArray(data) ? data : [];
}

/**
 * Reverse-geocode coordinates to an address string.
 *
 * @param {number} lat
 * @param {number} lon
 * @param {AbortSignal} [signal]
 * @returns {Promise<string>}
 */
export async function reverseGeocode(lat, lon, signal) {
  try {
    const params = new URLSearchParams({
      format: 'jsonv2',
      lat: String(lat),
      lon: String(lon),
      addressdetails: '1',
    });
    const url = `https://nominatim.openstreetmap.org/reverse?${params.toString()}`;
    const res = await fetch(url, {
      signal,
      headers: {
        'Accept': 'application/json',
        'User-Agent': 'SmartLostPersonAssistanceSystem/2.0 (caregiver-dashboard)',
      },
    });
    if (!res.ok) return `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
    const data = await res.json();
    return data.display_name || `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
  } catch {
    return `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
  }
}

/**
 * Browser Geolocation helper with clear error messages.
 *
 * @param {PositionOptions} [options]
 * @returns {Promise<{latitude: number, longitude: number, accuracy: number}>}
 */
export function getCurrentLocation(options = { enableHighAccuracy: true, timeout: 10000 }) {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error('Geolocation is not supported by your browser.'));
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        resolve({
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracy: pos.coords.accuracy,
        });
      },
      (err) => {
        let msg = 'Failed to retrieve current location.';
        if (err.code === err.PERMISSION_DENIED) {
          msg = 'Location permission was denied. Please allow location access in your browser settings.';
        } else if (err.code === err.POSITION_UNAVAILABLE) {
          msg = 'Location information is unavailable on your device.';
        } else if (err.code === err.TIMEOUT) {
          msg = 'Location request timed out. Please try again.';
        }
        const error = new Error(msg);
        error.code = err.code;
        reject(error);
      },
      options
    );
  });
}
