// Uses Vercel Proxy Rewrite in production when VITE_API_BASE_URL is empty ('') to eliminate Mixed Content & CORS errors
export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '');

let refreshPromise = null;

/**
 * Build standard request headers with user timezone, JWT Bearer token, and default JSON Content-Type.
 */
export function buildHeaders(options = {}) {
  const accessToken = localStorage.getItem('access_token');
  const headers = { ...options.headers };

  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (tz) headers['X-User-Timezone'] = tz;
  } catch {
    // Ignore timezone resolution errors in restricted environments
  }

  if (accessToken && !headers['Authorization']) {
    headers['Authorization'] = `Bearer ${accessToken}`;
  }

  if (!(options.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  return headers;
}

/**
 * Exchange refresh token for a new access/refresh token pair.
 * Deduplicates concurrent refresh requests using an in-flight promise lock.
 */
async function refreshTokenPair(refreshToken) {
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });

      if (!res.ok) return false;

      const data = await res.json();
      localStorage.setItem('access_token', data.access_token);
      localStorage.setItem('refresh_token', data.refresh_token);
      return true;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

/**
 * Shared fetch wrapper used by both JSON requests and SSE streaming.
 * Automatically injects auth/timezone headers and retries once on 401 after refreshing tokens.
 */
export async function fetchWithAuthRetry(endpoint, options = {}) {
  const headers = buildHeaders(options);
  const config = { ...options, headers };

  let response = await fetch(`${API_BASE_URL}${endpoint}`, config);

  if (
    response.status === 401 &&
    endpoint !== '/api/v1/auth/login' &&
    endpoint !== '/api/v1/auth/register'
  ) {
    const refreshToken = localStorage.getItem('refresh_token');
    if (refreshToken) {
      const refreshed = await refreshTokenPair(refreshToken);
      if (refreshed) {
        const retryHeaders = {
          ...headers,
          Authorization: `Bearer ${localStorage.getItem('access_token')}`,
        };
        response = await fetch(`${API_BASE_URL}${endpoint}`, {
          ...config,
          headers: retryHeaders,
        });
      } else {
        window.dispatchEvent(new Event('auth:logout'));
      }
    } else {
      window.dispatchEvent(new Event('auth:logout'));
    }
  }

  return response;
}

/**
 * Extract a user-friendly error message from a failed FastAPI/HTTP response.
 */
export async function extractErrorMessage(response, fallbackPrefix = 'Request failed') {
  let errorMessage = `${fallbackPrefix} with status ${response.status}`;
  try {
    const errorData = await response.json();
    if (errorData.detail) {
      if (typeof errorData.detail === 'string') {
        errorMessage = errorData.detail;
      } else if (Array.isArray(errorData.detail)) {
        errorMessage = errorData.detail
          .map((d) => d.msg || (typeof d === 'string' ? d : JSON.stringify(d)))
          .join(', ');
      } else {
        errorMessage = JSON.stringify(errorData.detail);
      }
    }
  } catch {
    // Ignore non-JSON error bodies
  }
  return errorMessage;
}

/**
 * JSON request helper backed by fetchWithAuthRetry.
 */
export async function request(endpoint, options = {}) {
  const response = await fetchWithAuthRetry(endpoint, options);

  if (!response.ok) {
    throw new Error(await extractErrorMessage(response));
  }

  if (response.status === 204) {
    return null;
  }

  return response.json();
}

/**
 * Parse a Server-Sent Events (SSE) ReadableStream and dispatch typed callbacks.
 */
export async function parseSSEStream(body, { onAgentStart, onToken, onDone, onError } = {}) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split('\n\n');
    buffer = parts.pop() || '';

    for (const part of parts) {
      if (!part.trim()) continue;
      const lines = part.split('\n');
      let eventType = 'message';
      let dataStr = '';

      for (const line of lines) {
        if (line.startsWith('event:')) eventType = line.slice(6).trim();
        else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
      }

      if (!dataStr) continue;
      try {
        const data = JSON.parse(dataStr);
        if (eventType === 'agent_start' && onAgentStart) onAgentStart(data);
        else if (eventType === 'token' && onToken) onToken(data);
        else if (eventType === 'done' && onDone) onDone(data);
        else if (eventType === 'error' && onError) onError(data);
      } catch {
        // Ignore malformed SSE JSON payload
      }
    }
  }
}

/**
 * Check backend liveness via GET /health with a short timeout.
 */
export async function checkHealth(timeoutMs = 4000) {
  try {
    const res = await fetch(`${API_BASE_URL}/health`, {
      signal: AbortSignal.timeout(timeoutMs),
    });
    return res.ok;
  } catch {
    return false;
  }
}
