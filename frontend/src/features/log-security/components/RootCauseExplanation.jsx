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
  useState(() => {
    load()
  }, [incidentId])

  if (loading) {
    return (
      <Section title="Root-cause analysis">
        <p className="gs-note">Loading…</p>
      </Section>
    )
  }

  if (error) {
    return (
      <Section title="Root-cause analysis">
        <p className="gs-note" style={{ color: 'var(--gs-danger)' }}>
          {error}
        </p>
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
      <div className="gs-card gs-card--pad" style={{ padding: '11px 13px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <span style={{ color: 'var(--gs-text)', fontWeight: 500 }}>{rca.title}</span>
          <span className="gs-note">confidence {rca.confidence}</span>
        </div>
        <p style={{ marginTop: 4, fontSize: '0.82rem', color: 'var(--gs-muted)' }}>{rca.body}</p>
      </div>

      <h4 className="gs-kv-label" style={{ marginTop: 14 }}>
        Category: {rca.category}
      </h4>
      <p className="gs-note">affected stages: {rca.affected_stages.join(', ') || 'none'}</p>

      <h4 className="gs-kv-label" style={{ marginTop: 14 }}>
        Timeline
      </h4>
      {rca.timeline && rca.timeline.length > 0 ? (
        <ul style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
          {rca.timeline.map((entry, index) => (
            <li key={index} className="gs-card" style={{ padding: '9px 11px' }}>
              <span className="gs-mono">{entry.event}</span>
              <p className="gs-note" style={{ marginTop: 2 }}>
                {entry.description}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="gs-note">No timeline events.</p>
      )}

      <h4 className="gs-kv-label" style={{ marginTop: 14 }}>
        Recommended actions
      </h4>
      {rca.recommended_actions && rca.recommended_actions.length > 0 ? (
        <ul style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
          {rca.recommended_actions.map((action, index) => (
            <li key={index} className="gs-card" style={{ padding: '9px 11px', fontSize: '0.8rem', color: 'var(--gs-muted)' }}>
              {action}
            </li>
          ))}
        </ul>
      ) : (
        <p className="gs-note">No recommended actions.</p>
      )}
    </Section>
  )
}
