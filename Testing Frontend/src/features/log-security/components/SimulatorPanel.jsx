import { useState } from 'react'
import { SIMULATION_SCENARIOS } from '../types'
import { runSimulation } from '../services/api'
import { Section } from './StateViews'

/**
 * Simulator trigger. Posts a canonical scenario to the frozen
 * `POST /simulations/run` contract; the backend generates + persists the
 * batch and runs detection synchronously. Requires the write API key.
 */
export default function SimulatorPanel({ apiKey, onRun }) {
  const [selected, setSelected] = useState(SIMULATION_SCENARIOS[0].name)
  const [running, setRunning] = useState(false)
  const [status, setStatus] = useState(null)
  const [error, setError] = useState(null)

  const hasKey = apiKey.trim().length > 0

  async function handleRun() {
    const scenario = SIMULATION_SCENARIOS.find((s) => s.name === selected)
    if (!scenario) return
    setRunning(true)
    setError(null)
    setStatus(null)
    try {
      const res = await runSimulation(scenario, apiKey)
      setStatus(`Simulation ${res.simulation_id} started (${res.status}). Refreshing dashboard…`)
      onRun?.()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Simulation failed')
    } finally {
      setRunning(false)
    }
  }

  return (
    <Section title="Simulator">
      <p className="mb-2 text-xs text-slate-500">
        Run a canonical scenario (Normal + S1–S10). Detection runs on the
        generated batch; new incidents appear below.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="sim-scenario">
          Scenario
        </label>
        <select
          id="sim-scenario"
          name="scenario-select"
          aria-label="Run scenario"
          value={selected}
          onChange={(e) => setSelected(e.target.value)}
          className="rounded border border-slate-300 px-2 py-1 text-xs focus:border-slate-500 focus:outline-none"
        >
          {SIMULATION_SCENARIOS.map((s) => (
            <option key={s.name} value={s.name}>
              {s.name}
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={handleRun}
          disabled={!hasKey || running}
          title={hasKey ? 'Run selected scenario' : 'Add a write API key to run a simulation'}
          className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white disabled:cursor-not-allowed disabled:opacity-40"
        >
          {running ? 'Running…' : 'Run simulation'}
        </button>
      </div>
      {!hasKey && (
        <p className="mt-2 text-[11px] text-slate-400">
          Add a write API key above to run a simulation.
        </p>
      )}
      {status && <p className="mt-2 text-[11px] text-emerald-600">{status}</p>}
      {error && <p className="mt-2 text-[11px] text-red-600">{error}</p>}
    </Section>
  )
}
