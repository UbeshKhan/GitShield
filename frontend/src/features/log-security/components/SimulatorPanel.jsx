import { useState } from 'react'
import { Play } from 'lucide-react'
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
    const scenario = SIMULATION_SCENARIOS.find((entry) => entry.name === selected)
    if (!scenario) return
    setRunning(true)
    setError(null)
    setStatus(null)
    try {
      const result = await runSimulation(scenario, apiKey)
      setStatus(`Simulation ${result.simulation_id} started (${result.status}). Refreshing dashboard…`)
      onRun?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Simulation failed')
    } finally {
      setRunning(false)
    }
  }

  return (
    <Section title="Simulator">
      <p className="gs-note" style={{ marginBottom: 10 }}>
        Run a canonical scenario (Normal + S1–S10). Detection runs on the
        generated batch; new incidents appear below.
      </p>

      <div className="gs-field" style={{ gap: 8 }}>
        <label className="gs-sr-only" htmlFor="sim-scenario" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden' }}>
          Scenario
        </label>
        <select
          id="sim-scenario"
          name="scenario-select"
          aria-label="Run scenario"
          className="gs-select"
          value={selected}
          onChange={(event) => setSelected(event.target.value)}
        >
          {SIMULATION_SCENARIOS.map((scenario) => (
            <option key={scenario.name} value={scenario.name}>
              {scenario.name}
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={handleRun}
          disabled={!hasKey || running}
          title={hasKey ? 'Run selected scenario' : 'Add a write API key to run a simulation'}
          className="gs-btn gs-btn--primary gs-btn--block"
        >
          <Play size={13} aria-hidden="true" />
          {running ? 'Running…' : 'Run simulation'}
        </button>
      </div>

      {!hasKey && <p className="gs-note" style={{ marginTop: 8 }}>Add a write API key above to run a simulation.</p>}
      {status && (
        <p className="gs-note" style={{ marginTop: 8, color: 'var(--gs-accent)' }}>
          {status}
        </p>
      )}
      {error && (
        <p className="gs-note" style={{ marginTop: 8, color: 'var(--gs-danger)' }}>
          {error}
        </p>
      )}
    </Section>
  )
}
