/**
 * LogGuard API client (TypeScript port into GitShield's testing frontend).
 *
 * Thin fetch wrapper over the frozen `/api/v1` contract
 * (docs/logguard/LOGGUARD_API_CONTRACTS.md). No endpoints or fields are
 * invented here — each function maps 1:1 to a documented response DTO.
 *
 * Error model:
 *  - `NetworkError`  -> the request never reached a responding server
 *                      (backend down / no route): the "disconnected" state.
 *  - `ApiError`      -> the server answered with a non-2xx HTTP status
 *                      (carries `status` + the frozen {detail,status,timestamp}).
 *
 * Uses GitShield's VITE_API_BASE_URL convention (see config/api.js): the
 * LogGuard API is same-origin under `/api/v1`.
 */
import { API_BASE_URL } from '../../../config/api.js'
import type { DiscrepancyView } from '../discrepancy/discrepancyTypes'
import type {
  BatchAccepted,
  Collector,
  DashboardSummary,
  Explanation,
  IncidentDetail,
  IncidentSummary,
  Pipeline,
  PipelineHealth,
  RootCauseAnalysis,
  SimulationRun,
  SimulationScenarioInput,
} from '../types'

const BASE = ((API_BASE_URL as string | undefined) ?? '').replace(/\/+$/, '')
const PREFIX = '/api/v1'

function url(path: string): string {
  return `${BASE}${PREFIX}${path}`
}

export class NetworkError extends Error {
  constructor(message = 'Could not reach the LogGuard backend') {
    super(message)
    this.name = 'NetworkError'
  }
}

export class ApiError extends Error {
  constructor(public status: number, public detail: string) {
    super(detail || `Request failed with status ${status}`)
    this.name = 'ApiError'
  }
}

interface RequestOptions {
  method?: string
  body?: unknown
  headers?: Record<string, string>
  /** Include the UUIDv4 write-key (X-API-KEY) for POST endpoints. */
  apiKey?: string
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...(opts.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    ...opts.headers,
  }
  if (opts.apiKey) headers['X-API-KEY'] = opts.apiKey

  let res: Response
  try {
    res = await fetch(url(path), {
      method: opts.method ?? 'GET',
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    })
  } catch {
    // fetch rejects only on network failure / CORS / DNS -> "disconnected".
    throw new NetworkError()
  }

  if (!res.ok) {
    let detail = res.statusText || `HTTP ${res.status}`
    try {
      const body = (await res.json()) as { detail?: string }
      if (body && typeof body.detail === 'string') detail = body.detail
    } catch {
      /* non-JSON error body: keep the statusText */
    }
    throw new ApiError(res.status, detail)
  }

  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

// ---------------------------------------------------------------------------
// Read endpoints (public — no X-API-KEY required, matrix A14)
// ---------------------------------------------------------------------------

export const getDashboardSummary = () => request<DashboardSummary>('/dashboard/summary')
export const getPipelines = () => request<Pipeline[]>('/pipelines')
export const getPipelineHealth = (pipelineId: string) =>
  request<PipelineHealth>(`/pipelines/${encodeURIComponent(pipelineId)}/health`)
export const getIncidents = () => request<IncidentSummary[]>('/incidents')
export const getIncident = (id: string) => request<IncidentDetail>(`/incidents/${encodeURIComponent(id)}`)
export const getIncidentRootCause = (id: string) =>
  request<RootCauseAnalysis>(`/incidents/${encodeURIComponent(id)}/root-cause`)
export const getCollectors = () => request<Collector[]>('/collectors')
/** CP-15 read-only pipeline discrepancy views (latest window per source). */
export const getPipelineDiscrepancies = () =>
  request<DiscrepancyView[]>('/pipeline-discrepancies')

// ---------------------------------------------------------------------------
// Write endpoints (require X-API-KEY, matrix A14)
// ---------------------------------------------------------------------------

/** Trigger an AI explanation. `force` regenerates when one already exists. */
export function explainIncident(
  id: string,
  apiKey: string,
  force = false,
): Promise<Explanation> {
  return request<Explanation>(`/incidents/${encodeURIComponent(id)}/explain`, {
    method: 'POST',
    body: { force },
    apiKey,
  })
}

/** Ingest a telemetry batch (used by the Vector demo / manual testing). */
export function postBatch(
  batch: unknown,
  apiKey: string,
): Promise<BatchAccepted> {
  return request<BatchAccepted>('/telemetry/batches', { method: 'POST', body: batch, apiKey })
}

/** Trigger a simulator scenario. The backend generates + persists the batch
 *  and runs detection synchronously, returning 202
 *  {simulation_id, start_time, status}. */
export function runSimulation(
  scenario: SimulationScenarioInput,
  apiKey: string,
): Promise<SimulationRun> {
  return request<SimulationRun>('/simulations/run', {
    method: 'POST',
    body: { scenario },
    apiKey,
  })
}
