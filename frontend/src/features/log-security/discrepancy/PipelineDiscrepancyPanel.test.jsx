import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import PipelineDiscrepancyPanel from './PipelineDiscrepancyPanel'
import {
  confidenceLabel,
  formatPct,
  formatTime,
  locationLabel,
  recoveryLabel,
  stateLabel,
  worstState,
} from './pipelineDiscrepancy'

const confirmedView = {
  pipeline_id: '550e8400-e29b-41d4-a716-446655440010',
  source_id: 'orders-api',
  window_start: '2026-01-01T12:00:00+00:00',
  window_end: '2026-01-01T12:01:00+00:00',
  state: 'confirmed',
  stages: [
    {
      stage: 'collector',
      from_stage: 'entry',
      expected: 1000,
      observed: 900,
      missing: 100,
      unexplained_missing: 100,
      duplicate_count: 0,
      discrepancy_pct: 0.1,
      state: 'confirmed',
      confidence: 0.85,
    },
    {
      stage: 'transmitter',
      from_stage: 'collector',
      expected: 900,
      observed: 900,
      missing: 0,
      unexplained_missing: 0,
      duplicate_count: 0,
      discrepancy_pct: 0,
      state: 'consistent',
      confidence: 0.9,
    },
  ],
  missing_total: 100,
  discrepancy_pct: 0.1,
  first_discrepancy_stage: 'collector',
  location_certain: true,
  evidence: [
    {
      kind: 'stage_count_gap',
      description: '100 unexplained missing events at collector',
      metrics: { expected: 1000, observed: 900 },
      timestamp: '2026-01-01T12:01:00+00:00',
    },
  ],
  priority: 'critical',
  confidence: 0.85,
  recovery_status: 'not_recovered',
  incident_id: '11111111-1111-4111-8111-111111111111',
  incident_state: 'confirmed',
  detected_at: '2026-01-01T12:01:05+00:00',
}

const insufficientView = {
  ...confirmedView,
  source_id: 'billing-api',
  state: 'insufficient',
  stages: [
    {
      stage: 'transmitter',
      from_stage: 'collector',
      expected: null,
      observed: 900,
      missing: 0,
      unexplained_missing: 0,
      duplicate_count: 0,
      discrepancy_pct: 0,
      state: 'insufficient',
      confidence: 0.2,
    },
  ],
  missing_total: 0,
  discrepancy_pct: 0,
  first_discrepancy_stage: null,
  location_certain: false,
  evidence: [
    {
      kind: 'insufficient_telemetry',
      description: 'No transmitted count reported',
      metrics: {},
      timestamp: '2026-01-01T12:01:00+00:00',
    },
  ],
  priority: null,
  confidence: null,
  recovery_status: 'not_recovered',
  incident_id: null,
  incident_state: null,
}

describe('PipelineDiscrepancyPanel', () => {
  it('shows expected and observed counts with the discrepancy percentage', () => {
    render(<PipelineDiscrepancyPanel views={[confirmedView]} />)
    expect(screen.getByText('orders-api')).toBeInTheDocument()
    expect(screen.getByText('source → collector')).toBeInTheDocument()
    expect(screen.getByText('1000 → 900')).toBeInTheDocument()
    expect(screen.getAllByText('10.0%').length).toBeGreaterThan(0)
    expect(screen.getByText('−100')).toBeInTheDocument()
  })

  it('shows severity, first stage, confidence and recovery status', () => {
    render(<PipelineDiscrepancyPanel views={[confirmedView]} />)
    expect(screen.getByText('Confirmed discrepancy')).toBeInTheDocument()
    expect(screen.getByText('Critical')).toBeInTheDocument()
    expect(screen.getByText('collector')).toBeInTheDocument()
    expect(screen.getByText('high confidence')).toBeInTheDocument()
    expect(screen.getByText('Not recovered')).toBeInTheDocument()
    expect(screen.getByText('First divergence at collector')).toBeInTheDocument()
    expect(screen.getByText('Loss location')).toBeInTheDocument()
    expect(screen.getAllByText('confirmed').length).toBeGreaterThan(0)
  })

  it('states that telemetry is insufficient instead of claiming a loss', () => {
    render(<PipelineDiscrepancyPanel views={[insufficientView]} />)
    expect(screen.getByText('Insufficient telemetry')).toBeInTheDocument()
    expect(screen.getByText('not measurable')).toBeInTheDocument()
    expect(screen.getByText('No loss location claimed')).toBeInTheDocument()
    expect(screen.getByText('no incident')).toBeInTheDocument()
  })

  it('renders an empty state when no windows exist', () => {
    render(<PipelineDiscrepancyPanel views={[]} />)
    expect(screen.getByText(/No stage-count windows received yet/)).toBeInTheDocument()
  })

  it('offers a refresh action when a handler is given', () => {
    const onRefresh = vi.fn()
    render(<PipelineDiscrepancyPanel views={[]} onRefresh={onRefresh} />)
    screen.getByRole('button', { name: 'Refresh' }).click()
    expect(onRefresh).toHaveBeenCalledTimes(1)
  })
})

describe('pipelineDiscrepancy helpers', () => {
  it('formats percentages and labels', () => {
    expect(formatPct(0.1)).toBe('10.0%')
    expect(formatPct(null)).toBe('—')
    expect(stateLabel('suspected')).toBe('Suspected discrepancy')
    expect(recoveryLabel('unverified')).toMatch(/unverified/)
    expect(confidenceLabel(0.4)).toBe('low confidence')
    expect(formatTime('not-a-date')).toBe('—')
    expect(formatTime('2026-01-01T12:00:00Z')).not.toBe('—')
  })

  it('never claims a location without a confirmed stage', () => {
    const unconfirmed = { ...confirmedView, first_discrepancy_stage: 'processor', location_certain: false }
    expect(locationLabel(unconfirmed)).toMatch(/location unconfirmed/)
  })

  it('reports the worst state across sources', () => {
    expect(worstState([confirmedView, insufficientView])).toBe('confirmed')
    expect(worstState([{ ...confirmedView, state: 'consistent' }, insufficientView])).toBe(
      'insufficient',
    )
  })
})
