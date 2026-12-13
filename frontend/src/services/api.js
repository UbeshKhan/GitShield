// ---------------------------------------------------------------------------
// Centralized API service.
//
// Every request to the GitShield backend goes through `api` below. UI
// components never call `fetch` directly, so error/loading handling stays in
// one place and is easy to understand.
//
// The backend holds all credentials (GitHub token, LLM keys). This client
// never sends or stores any secrets in the browser.
// ---------------------------------------------------------------------------

import { API_BASE_URL } from '../config/api.js'

// Access token for the current Supabase session. It is kept in memory only.
let authToken = null

export function setAuthToken(token) {
  authToken = token || null
}

// Other API clients (LogGuard) use the same in-memory token.
export function getAuthToken() {
  return authToken
}

export class ApiError extends Error {
  constructor(message, { status = null, network = false } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status // HTTP status when the backend answered, else null
    this.network = network // true when the backend was unreachable
  }
}

async function request(path, { method = 'GET', body, timeoutMs = 30000 } = {}) {
  const url = `${API_BASE_URL}${path}`

  // AbortController gives us a hard cap so a stuck backend can't hang the UI.
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)

  const headers = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (authToken) headers.Authorization = `Bearer ${authToken}`

  let response
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
      // Authentication uses the Bearer token above, not cookies.
      credentials: 'omit',
      signal: controller.signal,
    })
  } catch (err) {
    // Network-level failure (backend down, CORS blocked, DNS, timeout…).
    const timedOut = err.name === 'AbortError'
    throw new ApiError(
      timedOut
        ? `Timed out reaching the backend at ${API_BASE_URL}`
        : `Cannot reach the backend at ${API_BASE_URL}. Is it running?`,
      { network: true }
    )
  } finally {
    clearTimeout(timer)
  }

  // Parse the body once; most GitShield endpoints return JSON.
  let data = null
  const text = await response.text()
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = text // non-JSON body (e.g. a plain-text error)
    }
  }

  if (!response.ok) {
    const detail =
      data && typeof data === 'object' && data.detail
        ? data.detail
        : data && typeof data === 'string'
          ? data
          : `Request failed with HTTP ${response.status}`
    throw new ApiError(detail, { status: response.status })
  }

  return data
}

// ---------------------------------------------------------------------------
// Endpoints (mirror of the backend routes).
// ---------------------------------------------------------------------------

export const api = {
  // GET /health -> { status, app, version, env, ai_provider, github_configured, database_ok }
  health: () => request('/health'),

  // GET /meta -> { app_env, ai_provider, ai_model, github_token_configured, supported_source_extensions }
  meta: () => request('/meta'),

  // GET /settings -> current user's provider configuration
  getSettings: () => request('/settings'),

  // PUT /settings -> { ai_provider, effective_provider }
  updateSettings: (body) => request('/settings', { method: 'PUT', body }),

  // PUT /settings/credentials -> save a Gemini/Groq key for this user.
  // The key is sent once over HTTPS and never stored in browser storage.
  saveCredential: (body) =>
    request('/settings/credentials', { method: 'PUT', body }),

  // DELETE /settings/credentials/{provider} -> remove this user's saved key.
  deleteCredential: (provider) =>
    request(`/settings/credentials/${encodeURIComponent(provider)}`, {
      method: 'DELETE',
    }),

  // POST /settings/test -> live provider connectivity check
  testProvider: (body) =>
    request('/settings/test', { method: 'POST', body, timeoutMs: 60000 }),

  // POST /analysis/start
  // body: { owner, name, branch?, wait? }  -> 202 RunOut { id, owner, name, branch, status, report_id, ... }
  startAnalysis: (payload) =>
    request('/analysis/start', { method: 'POST', body: payload }),

  // GET /analysis/{id} -> RunOut
  getAnalysis: (analysisId) => request(`/analysis/${encodeURIComponent(analysisId)}`),

  // GET /reports -> [ { id, repository, branch, generated_at, ai_provider, total_findings, top_severity } ]
  listReports: () => request('/reports'),

  // GET /reports/{id} -> full report object
  getReport: (reportId) => request(`/reports/${encodeURIComponent(reportId)}`),

  // GET /auth/me -> identity from the verified Supabase token
  me: () => request('/auth/me'),
}

// Export API_BASE_URL so consumers can check the target endpoint
export { API_BASE_URL }