import { describe, expect, it } from 'vitest'
import {
  assessSecurityIncident,
  computeStageDeltas,
  deriveGeneratedCount,
  PIPELINE_ORDER,
} from '../lib/security'

function detail(priority, evidence) {
  return {
    id: 'i1',
    pipeline_id: 'p1',
    batch_id: 'b1',
    detected_at: '2026-12-11T18:00:00.000Z',
    status: 'open',
    priority,
    evidence,
    explanation: null,
  }
}

describe('assessSecurityIncident', () => {
  it('escalates high loss at a core stage to critical', () => {
    const d = detail('high', [
      {
        id: 'e1',
        type: 'transmission_loss',
        description: 'loss at transmitter',
        metrics: { stage: 'transmitter', loss_pct: 0.06 },
        timestamp: 't',
      },
    ])
    const a = assessSecurityIncident(d)
    expect(a.coreStages).toEqual(['transmitter'])
    expect(a.effectivePriority).toBe('critical')
    expect(a.note).toMatch(/core stage/i)
  })

  it('keeps priority when no core stage is involved', () => {
    const d = detail('high', [
      {
        id: 'e1',
        type: 'collection_loss',
        description: 'loss at collector',
        metrics: { stage: 'collector', loss_pct: 0.06 },
        timestamp: 't',
      },
    ])
    const a = assessSecurityIncident(d)
    expect(a.coreStages).toEqual([])
    expect(a.effectivePriority).toBe('high')
  })

  it('reads detected_stages for multi-stage loss', () => {
    const d = detail('critical', [
      {
        id: 'e1',
        type: 'multi_stage_loss',
        description: 'multi',
        metrics: { detected_stages: ['collector', 'transmitter'] },
        timestamp: 't',
      },
    ])
    const a = assessSecurityIncident(d)
    expect(a.coreStages).toEqual(['transmitter'])
    expect(a.effectivePriority).toBe('critical')
  })
})

describe('computeStageDeltas', () => {
  it('flags a lossy transition and a clean one', () => {
    const metrics = {
      collector_events: 1000,
      transmitter_events: 900,
      processor_events: 900,
      storage_events: 900,
    }
    const deltas = computeStageDeltas(metrics, PIPELINE_ORDER)
    // collector(1000) -> transmitter(900): 100 missing > 5% of 1000 => suspicious
    expect(deltas[0].suspicious).toBe(true)
    // transmitter(900) -> processor(900): clean
    expect(deltas[1].missing).toBe(0)
    expect(deltas[1].suspicious).toBe(false)
  })

  it('uses the absolute path at low volume', () => {
    const metrics = {
      collector_events: 50,
      transmitter_events: 44,
      processor_events: 44,
      storage_events: 44,
    }
    const [first] = computeStageDeltas(metrics, PIPELINE_ORDER)
    // 6 missing > 5 (absolute) at volume < 100 => suspicious
    expect(first.suspicious).toBe(true)
  })
})

describe('deriveGeneratedCount', () => {
  it('returns expected from loss evidence when present', () => {
    const d = detail('high', [
      {
        id: 'e1',
        type: 'collection_loss',
        description: 'x',
        metrics: { expected: 1000, actual: 900 },
        timestamp: 't',
      },
    ])
    expect(deriveGeneratedCount(d)).toBe(1000)
  })

  it('returns null when no incident or no expected', () => {
    expect(deriveGeneratedCount(null)).toBeNull()
    expect(deriveGeneratedCount(detail('low', []))).toBeNull()
  })
})
