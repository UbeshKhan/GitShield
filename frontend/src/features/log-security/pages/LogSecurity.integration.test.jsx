/**
 * CP-16 integration test: CP-14 and CP-15 render on the same dashboard.
 *
 * Stubs only the API calls, so the real page, the real MissingSourcesSection
 * and the real PipelineDiscrepancyPanel all render together.
 */
import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LogSecurityPage from './LogSecurity'
import * as api from '../services/api'

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    getDashboardSummary: vi.fn(),
    getPipelines: vi.fn(),
    getIncidents: vi.fn(),
    getIncident: vi.fn(),
    getPipelineHealth: vi.fn(),
    getPipelineDiscrepancies: vi.fn(),
    getCollectors: vi.fn(),
    runSimulation: vi.fn(),
  }
})

const m = api

const SUMMARY = { total_incidents: 2, open_incidents: 2, high_priority: 1, last_update: 'now' }
const PIPELINES = [
  {
    id: '550e8400-e29b-41d4-a716-446655440010',
    name: 'Example Pipeline',
    stages: ['collector', 'transmitter', 'processor', 'storage'],
    created_at: '',
    updated_at: '',
  },
]
const HEALTH = {
  pipeline_id: '550e8400-e29b-41d4-a716-446655440010',
  status: 'healthy',
  last_batch_time: '2026-12-12T10:00:00.000Z',
  metrics: { collector_events: 1000, transmitter_events: 900, processor_events: 900, storage_events: 900 },
}
const INCIDENTS = [
  {
    id: 'i-silence',
    pipeline_id: '550e8400-e29b-41d4-a716-446655440010',
    batch_id: 'b1',
    detected_at: '2026-12-12T10:20:00.000Z',
    status: 'open',
    priority: 'high',
    summary: "Source 'app-1' (app-1) was silent for 20.0 minutes (threshold 15.0m).",
  },
]
const DISCREPANCIES = [
  {
    pipeline_id: '550e8400-e29b-41d4-a716-446655440010',
    source_id: 'orders-api',
    window_start: '2026-12-12T10:00:00+00:00',
    window_end: '2026-12-12T10:01:00+00:00',
    state: 'confirmed',
    stages: [
      {
        stage: 'collector',
        from_stage: 'entry',
        expected: 1000,
        observed: 800,
        missing: 200,
        unexplained_missing: 200,
        duplicate_count: 0,
        discrepancy_pct: 0.2,
        state: 'confirmed',
        confidence: 0.85,
      },
    ],
    missing_total: 200,
    discrepancy_pct: 0.2,
    first_discrepancy_stage: 'collector',
    location_certain: true,
    evidence: [
      {
        kind: 'stage_count_gap',
        description: '200 unexplained missing events at collector',
        metrics: { expected: 1000, observed: 800 },
        timestamp: '2026-12-12T10:01:00+00:00',
      },
    ],
    priority: 'critical',
    confidence: 0.85,
    recovery_status: 'not_recovered',
    incident_id: '22222222-2222-4222-8222-222222222222',
    incident_state: 'confirmed',
    detected_at: '2026-12-12T10:01:05+00:00',
  },
]

beforeEach(() => {
  vi.clearAllMocks()
  m.getDashboardSummary.mockResolvedValue(SUMMARY)
  m.getPipelines.mockResolvedValue(PIPELINES)
  m.getPipelineHealth.mockResolvedValue(HEALTH)
  m.getIncidents.mockResolvedValue(INCIDENTS)
  m.getPipelineDiscrepancies.mockResolvedValue(DISCREPANCIES)
  m.getCollectors.mockResolvedValue([])
  m.getIncident.mockResolvedValue(null)
})

describe('LogSecurity integration (CP-14 + CP-15)', () => {
  it('shows the missing-source alert and the pipeline discrepancy panel together', async () => {
    render(<LogSecurityPage />)

    expect(
      await screen.findByText('Missing Sources & Disappearance Alerts (1)'),
    ).toBeInTheDocument()
    expect(screen.getAllByText(/was silent for 20.0 minutes/).length).toBeGreaterThan(0)

    expect(await screen.findByText('Pipeline discrepancies')).toBeInTheDocument()
    expect(screen.getByText('orders-api')).toBeInTheDocument()
    expect(screen.getByText('Confirmed discrepancy')).toBeInTheDocument()
    expect(screen.getByText('1000 → 800')).toBeInTheDocument()
    expect(screen.getByText('−200')).toBeInTheDocument()
  })

  it('shows separate empty states when neither detector has data', async () => {
    m.getIncidents.mockResolvedValue([])
    m.getPipelineDiscrepancies.mockResolvedValue([])
    render(<LogSecurityPage />)

    expect(
      await screen.findByText('Missing Sources & Disappearance Alerts (0)'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('All log sources are active and delivering expected volume.'),
    ).toBeInTheDocument()
    expect(
      await screen.findByText(/No stage-count windows received yet/),
    ).toBeInTheDocument()
  })

  it('keeps the dashboard usable when the discrepancy endpoint fails', async () => {
    m.getPipelineDiscrepancies.mockRejectedValue(
      new api.ApiError(404, 'Pipeline discrepancy API unavailable'),
    )
    render(<LogSecurityPage />)

    expect(await screen.findByText('Pipeline discrepancy API unavailable')).toBeInTheDocument()
    // CP-14 and the rest of the page still render.
    expect(
      await screen.findByText('Missing Sources & Disappearance Alerts (1)'),
    ).toBeInTheDocument()
    expect(screen.getByText('Pipeline health')).toBeInTheDocument()
  })
})
