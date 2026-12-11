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

  let response
  try {
    response = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    })
  } catch (err) {
    // Network-level failure (backend down, CORS blocked, DNS, timeout…).
    const timedOut = err.name === 'AbortError'
    throw new ApiError(
      timedOut
        ? `Timed out reaching the backend at ${API_BASE_URL}`
        : `Cannot reach the backend at ${API_BASE_URL}. Is it running?`,
      { network: true },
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
}

export { API_BASE_URL }
