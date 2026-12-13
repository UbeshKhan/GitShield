import { useState } from 'react'
import { explainIncident, ApiError, NetworkError } from '../services/api'
import { SeverityBadge, StatusBadge } from './Badge'
import SecurityPrioritization from './SecurityPrioritization'
import RootCauseExplanation from './RootCauseExplanation'
import { Empty, Section } from './StateViews'

/** Detail view: evidence, root-cause explanation (+ AI trigger), security view. */
export default function IncidentDetail({ detail, apiKey }) {
  const [explanation, setExplanation] = useState(detail.explanation)
  const [explaining, setExplaining] = useState(false)
  const [explainError, setExplainError] = useState(null)

  async function onExplain(force) {
    setExplaining(true)
    setExplainError(null)
    try {
      const result = await explainIncident(detail.id, apiKey, force)
      setExplanation(result)
    } catch (err) {
      if (err instanceof NetworkError) {
        setExplainError('Disconnected — could not reach the backend to explain.')
      } else if (err instanceof ApiError && err.status === 409) {
        setExplainError('An explanation already exists — use "Regenerate" to replace it.')
      } else {
        setExplainError(err instanceof Error ? err.message : 'Explanation request failed.')
      }
    } finally {
      setExplaining(false)
    }
  }

  const showRegenerate = Boolean(detail.explanation) || Boolean(explanation)

  return (
    <Section
      title="Incident detail"
      actions={
        <div style={{ display: 'flex', gap: 6 }}>
          <StatusBadge status={detail.status} />
          <SeverityBadge priority={detail.priority} />
        </div>
      }
    >
      <p className="gs-sub" style={{ fontSize: '0.82rem' }}>
        Detected <span className="gs-mono">{detail.detected_at}</span> on batch{' '}
        <span className="gs-mono">{detail.batch_id.slice(0, 8)}</span>
      </p>

      <h4 className="gs-kv-label" style={{ marginTop: 14 }}>
        Evidence ({detail.evidence.length})
      </h4>
      {detail.evidence.length === 0 ? (
        <Empty message="No evidence attached." />
      ) : (
        <ul style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
          {detail.evidence.map((evidence) => (
            <li
              key={evidence.id}
              className="gs-card gs-card--pad"
              style={{ padding: '9px 11px', fontSize: '0.78rem' }}
            >
              <span className="gs-mono">{evidence.type}</span>
              <p style={{ marginTop: 2, color: 'var(--gs-muted)' }}>{evidence.description}</p>
            </li>
          ))}
        </ul>
      )}

      <div style={{ marginTop: 16 }}>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
            marginBottom: 8,
          }}
        >
          <h4 className="gs-kv-label">Root-cause explanation</h4>
          {apiKey ? (
            <div style={{ display: 'flex', gap: 6 }}>
              {showRegenerate && (
                <button
                  type="button"
                  onClick={() => onExplain(true)}
                  disabled={explaining}
                  className="gs-btn gs-btn--ghost gs-btn--sm"
                >
                  Regenerate
                </button>
              )}
              <button
                type="button"
                onClick={() => onExplain(false)}
                disabled={explaining}
                className="gs-btn gs-btn--primary gs-btn--sm"
              >
                {explaining ? 'Explaining…' : 'Explain now'}
              </button>
            </div>
          ) : (
            <span className="gs-note">add API key to explain</span>
          )}
        </div>

        {explainError ? (
          <p className="gs-alert" data-tone="bad">
            {explainError}
          </p>
        ) : null}

        {explanation ? (
          <div className="gs-card gs-card--pad" style={{ padding: '11px 13px' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
              <span style={{ color: 'var(--gs-text)', fontWeight: 500 }}>{explanation.title}</span>
              <span className="gs-note">confidence {(explanation.confidence * 100).toFixed(0)}%</span>
            </div>
            <p style={{ marginTop: 4, fontSize: '0.82rem', color: 'var(--gs-muted)' }}>
              {explanation.body}
            </p>
          </div>
        ) : (
          <Empty message="No explanation yet. Use “Explain now” (AI or deterministic fallback)." />
        )}
      </div>

      <div style={{ marginTop: 16 }}>
        <SecurityPrioritization detail={detail} />
      </div>

      <div style={{ marginTop: 16 }}>
        <RootCauseExplanation incidentId={detail.id} />
      </div>
    </Section>
  )
}
