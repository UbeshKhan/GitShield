import { useState } from 'react'
import { getIncidentRootCause, NetworkError } from '../services/api'
import { Empty, Section } from './StateViews'

/** Root-cause analysis view (CP-16): category, confidence, timeline,
 *  recommended actions. Fetches /api/v1/incidents/{id}/root-cause. */
export default function RootCauseExplanation({ incidentId }) {
  const [rca, setRca] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const result = await getIncidentRootCause(incidentId)
      setRca(result)
    } catch (err) {
      if (err instanceof NetworkError) {
        setError('Disconnected — could not reach the backend to load root-cause analysis.')
      } else {
        setError(err instanceof Error ? err.message : 'Failed to load root-cause analysis.')
      }
    } finally {
      setLoading(false)
    }
  }

  // Load on mount
  useState(() => { load() }, [incidentId])

  if (loading) {
    return (
      <Section title="Root-cause analysis">
        <p className="text-sm text-slate-500">Loading…</p>
      </Section>
    )
  }

  if (error) {
    return (
      <Section title="Root-cause analysis">
        <p className="text-sm text-red-600">{error}</p>
      </Section>
    )
  }

  if (!rca) {
    return (
      <Section title="Root-cause analysis">
        <Empty message="No root-cause analysis available." />
      </Section>
    )
  }

  return (
    <Section title="Root-cause analysis">
      <div className="rounded-md border border-slate-200 bg-white p-3 text-sm">
        <div className="flex items-center justify-between">
          <span className="font-medium text-slate-800">{rca.title}</span>
          <span className="text-xs text-slate-400">
            confidence {rca.confidence}
          </span>
        </div>
        <p className="mt-1 text-slate-600">{rca.body}</p>
      </div>

      <h4 className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
        Category: {rca.category}
      </h4>
      <p className="text-xs text-slate-500">
        affected stages: {rca.affected_stages.join(', ') || 'none'}
      </p>

      <h4 className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
        Timeline
      </h4>
      {rca.timeline && rca.timeline.length > 0 ? (
        <ul className="mt-1 space-y-1">
          {rca.timeline.map((entry, i) => (
            <li key={i} className="rounded-md border border-slate-200 bg-slate-50 p-2 text-xs">
              <span className="font-mono text-slate-700">{entry.event}</span>
              <div className="mt-0.5 text-slate-600">{entry.description}</div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-slate-500">No timeline events.</p>
      )}

      <h4 className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
        Recommended actions
      </h4>
      {rca.recommended_actions && rca.recommended_actions.length > 0 ? (
        <ul className="mt-1 space-y-1">
          {rca.recommended_actions.map((action, i) => (
            <li key={i} className="rounded-md border border-slate-200 bg-slate-50 p-2 text-xs">
              {action}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-slate-500">No recommended actions.</p>
      )}
    </Section>
  )
}
