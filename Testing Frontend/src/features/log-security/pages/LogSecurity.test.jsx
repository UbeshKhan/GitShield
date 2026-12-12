import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LogSecurityPage from './LogSecurity'
import * as api from '../services/api'

// Hoisting-safe mock: preserve the real error classes, stub only the calls.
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

const SUMMARY = { total_incidents: 2, open_incidents: 1, high_priority: 1, last_update: 'now' }
const PIPELINES = [
  {
    id: 'p1',
    name: 'Example Pipeline',
    stages: ['collector', 'transmitter', 'processor', 'storage'],
    created_at: '',
    updated_at: '',
  },
]
const HEALTH = {
  pipeline_id: 'p1',
  status: 'healthy',
  last_batch_time: '2026-12-11T18:00:00.000Z',
  metrics: {
    collector_events: 1000,
    transmitter_events: 900,
    processor_events: 900,
    storage_events: 900,
  },
}
const INCIDENTS = [
  {
    id: 'i1',
    pipeline_id: 'p1',
    batch_id: 'b1',
    detected_at: 't',
    status: 'open',
    priority: 'critical',
    summary: '100 of 1000 expected events missing at collector',
  },
]

beforeEach(() => {
  vi.clearAllMocks()
  m.getDashboardSummary.mockResolvedValue(SUMMARY)
  m.getPipelines.mockResolvedValue(PIPELINES)
  m.getPipelineHealth.mockResolvedValue(HEALTH)
  m.getIncidents.mockResolvedValue(INCIDENTS)
  m.getCollectors.mockResolvedValue([])
  m.getPipelineDiscrepancies.mockResolvedValue([])
  m.getIncident.mockResolvedValue(null)
})

describe('LogSecurityPage', () => {
  it('renders overview, pipeline counts and incidents when populated', async () => {
    render(<LogSecurityPage />)
    expect(await screen.findByText('Total incidents')).toBeInTheDocument()
    expect(await screen.findByText('Pipeline health')).toBeInTheDocument()
    expect(screen.getAllByText('900').length).toBeGreaterThan(0)
    expect(await screen.findByText(/missing at collector/i)).toBeInTheDocument()
    expect(screen.getByText(/^critical$/)).toBeInTheDocument()
  })

  it('shows a disconnected banner when reads cannot reach the backend', async () => {
    const net = new api.NetworkError()
    m.getDashboardSummary.mockRejectedValue(net)
    m.getIncidents.mockRejectedValue(net)
    m.getPipelineHealth.mockRejectedValue(net)
    render(<LogSecurityPage />)
    expect(await screen.findAllByText(/Disconnected from backend/i)).not.toHaveLength(0)
  })

  it('surfaces a per-section error for HTTP failures', async () => {
    const err = new api.ApiError(404, 'Pipeline p1 not found')
    m.getPipelineHealth.mockRejectedValue(err)
    render(<LogSecurityPage />)
    expect(await screen.findByText('Pipeline p1 not found')).toBeInTheDocument()
  })
})
