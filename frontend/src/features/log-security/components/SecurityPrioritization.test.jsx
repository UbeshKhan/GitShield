import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import SecurityPrioritization from './SecurityPrioritization'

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

describe('SecurityPrioritization', () => {
  it('shows the escalation for a core-stage high loss', () => {
    const d = detail('high', [
      {
        id: 'e1',
        type: 'transmission_loss',
        description: 'x',
        metrics: { stage: 'transmitter' },
        timestamp: 't',
      },
    ])
    render(<SecurityPrioritization detail={d} />)
    expect(screen.getByText(/^critical$/)).toBeInTheDocument()
    expect(screen.getByText(/core stage/i)).toBeInTheDocument()
  })

  it('retains priority when no core stage is involved', () => {
    const d = detail('medium', [
      {
        id: 'e1',
        type: 'collection_loss',
        description: 'x',
        metrics: { stage: 'collector' },
        timestamp: 't',
      },
    ])
    render(<SecurityPrioritization detail={d} />)
    expect(screen.getByText('medium', { exact: false })).toBeInTheDocument()
  })
})
