import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import SimulatorPanel from './SimulatorPanel'
import * as api from '../services/api'

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, runSimulation: vi.fn() }
})

const m = api

beforeEach(() => {
  vi.clearAllMocks()
})

describe('SimulatorPanel', () => {
  it('disables Run without a write key', () => {
    render(<SimulatorPanel apiKey="" />)
    expect(screen.getByRole('button', { name: /run simulation/i })).toBeDisabled()
    expect(screen.getByText(/add a write api key/i)).toBeInTheDocument()
  })

  it('runs the selected scenario with the key and notifies onRun', async () => {
    m.runSimulation.mockResolvedValue({ simulation_id: 'sim-1', status: 'running' })
    const onRun = vi.fn()
    render(<SimulatorPanel apiKey="KEY123" onRun={onRun} />)

    fireEvent.change(screen.getByRole('combobox', { name: 'Run scenario' }), {
      target: { value: 'collector_loss' },
    })
    fireEvent.click(screen.getByRole('button', { name: /run simulation/i }))

    await waitFor(() => expect(m.runSimulation).toHaveBeenCalledTimes(1))
    const [scenario, key] = m.runSimulation.mock.calls[0]
    expect(scenario.name).toBe('collector_loss')
    expect(key).toBe('KEY123')
    expect(await screen.findByText(/Simulation sim-1 started/i)).toBeInTheDocument()
    expect(onRun).toHaveBeenCalledTimes(1)
  })

  it('surfaces an error when the run fails', async () => {
    m.runSimulation.mockRejectedValue(new api.ApiError(401, 'Missing X-API-KEY header'))
    render(<SimulatorPanel apiKey="BAD" />)
    fireEvent.click(screen.getByRole('button', { name: /run simulation/i }))
    expect(await screen.findByText(/Missing X-API-KEY header/i)).toBeInTheDocument()
  })
})
