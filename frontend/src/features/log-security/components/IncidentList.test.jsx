import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import IncidentList from './IncidentList'

const SUMMARY = '100 of 1000 expected events missing at collector'
const INCIDENTS = [
  {
    id: 'i1',
    pipeline_id: 'p1',
    status: 'open',
    priority: 'critical',
    summary: SUMMARY,
    detected_at: '2026-12-11T18:00:00.000Z',
  },
]

describe('IncidentList', () => {
  it('renders a populated list with severity and status', () => {
    render(<IncidentList incidents={INCIDENTS} onSelect={() => {}} />)
    expect(screen.getByText(SUMMARY)).toBeInTheDocument()
    expect(screen.getByText('critical', { exact: false })).toBeInTheDocument()
    expect(screen.getByText('open', { exact: false })).toBeInTheDocument()
  })

  it('shows an empty state when there are no incidents', () => {
    render(<IncidentList incidents={[]} onSelect={() => {}} />)
    expect(screen.getByText(/No incidents detected/i)).toBeInTheDocument()
  })

  it('invokes onSelect with the incident id when clicked', () => {
    const onSelect = vi.fn()
    render(<IncidentList incidents={INCIDENTS} onSelect={onSelect} />)
    // The row button's accessible name is its summary (aria-label).
    fireEvent.click(screen.getByRole('button', { name: SUMMARY }))
    expect(onSelect).toHaveBeenCalledWith('i1')
  })
})
