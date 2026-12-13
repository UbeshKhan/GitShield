import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import StageCounts from './StageCounts'

const metrics = {
  collector_events: 900,
  transmitter_events: 900,
  processor_events: 900,
  storage_events: 900,
}

describe('StageCounts', () => {
  it('renders the four frozen stage counts', () => {
    render(<StageCounts metrics={metrics} />)
    expect(screen.getAllByText('900').length).toBeGreaterThan(0)
    expect(screen.getByText('collector', { exact: false })).toBeInTheDocument()
    expect(screen.getByText('storage', { exact: false })).toBeInTheDocument()
  })

  it('shows "—" for generated when it cannot be derived (documented gap)', () => {
    const { container } = render(<StageCounts metrics={metrics} />)
    // No detail => generated unavailable, documented via tooltip
    expect(container.textContent).toMatch(/—/)
    expect(container.querySelector('[title*="not exposed"]')).toBeTruthy()
  })
})
