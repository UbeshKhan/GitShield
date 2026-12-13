import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  getIncidents,
  getPipelineHealth,
  NetworkError,
  postBatch,
  runSimulation,
} from './api'
import { SIMULATION_SCENARIOS } from '../types'

function ok(body, status = 200) {
  return {
    ok: true,
    status,
    statusText: 'OK',
    json: async () => body,
  }
}

describe('api client', () => {
  // The port reuses GitShield's API_BASE_URL (default http://localhost:8000);
  // the frozen /api/v1 contract is preserved relative to that base.
  const BASE = 'http://localhost:8000'

  afterEach(() => vi.restoreAllMocks())

  it('returns parsed JSON for GET endpoints', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(ok([{ id: 'i1', priority: 'high' }]))
    const incidents = await getIncidents()
    expect(incidents[0].priority).toBe('high')
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}/api/v1/incidents`,
      expect.objectContaining({ method: 'GET' }),
    )
  })

  it('throws ApiError with the frozen detail on a non-2xx response', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 404,
      statusText: 'Not Found',
      json: async () => ({ detail: 'Incident i1 not found', status: 404, timestamp: 't' }),
    })
    await expect(getPipelineHealth('i1')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      detail: 'Incident i1 not found',
    })
  })

  it('classifies a network failure as NetworkError (disconnected)', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('fetch failed'))
    await expect(getIncidents()).rejects.toBeInstanceOf(NetworkError)
  })

  it('sends X-API-KEY for write endpoints', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(ok({ batch_id: 'b1', count: 1 }, 201))
    await postBatch({ events: [] }, 'KEY123')
    const [, init] = fetchMock.mock.calls[0]
    expect(init.headers['X-API-KEY']).toBe('KEY123')
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  it('runSimulation POSTs the frozen {scenario} envelope with the write key', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(ok({ simulation_id: 's1', start_time: 't', status: 'running' }, 202))
    const scenario = SIMULATION_SCENARIOS.find((s) => s.name === 'collector_loss')
    const res = await runSimulation(scenario, 'KEY123')
    expect(res.status).toBe('running')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${BASE}/api/v1/simulations/run`)
    expect(init.method).toBe('POST')
    expect(init.headers['X-API-KEY']).toBe('KEY123')
    const body = JSON.parse(init.body)
    expect(body.scenario.name).toBe('collector_loss')
  })

  it('ApiError keeps statusText when the body is not JSON', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 500,
      statusText: 'Internal server error',
      json: async () => {
        throw new Error('not json')
      },
    })

    const err = await getIncidents().catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.detail).toBe('Internal server error')
  })
})
