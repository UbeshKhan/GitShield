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
        <div className="flex items-center gap-2">
          <StatusBadge status={detail.status} />
          <SeverityBadge priority={detail.priority} />
        </div>
      }
    >
      <p className="text-sm text-slate-600">
        Detected <span className="font-mono text-xs">{detail.detected_at}</span> on batch{' '}
        <span className="font-mono text-xs">{detail.batch_id.slice(0, 8)}</span>
      </p>

      <h4 className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
        Evidence ({detail.evidence.length})
      </h4>
      {detail.evidence.length === 0 ? (
        <Empty message="No evidence attached." />
      ) : (
        <ul className="mt-1 space-y-1">
          {detail.evidence.map((ev) => (
            <li key={ev.id} className="rounded-md border border-slate-200 bg-slate-50 p-2 text-xs">
              <span className="font-mono text-slate-700">{ev.type}</span>
              <div className="mt-0.5 text-slate-600">{ev.description}</div>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-3">
        <div className="mb-1 flex items-center justify-between">
          <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Root-cause explanation
          </h4>
          {apiKey ? (
            <div className="flex gap-2">
              {showRegenerate && (
                <button
                  type="button"
                  onClick={() => onExplain(true)}
                  disabled={explaining}
                  className="rounded border border-slate-300 px-2 py-0.5 text-xs hover:bg-slate-100 disabled:opacity-50"
                >
                  Regenerate
                </button>
              )}
              <button
                type="button"
                onClick={() => onExplain(false)}
                disabled={explaining}
                className="rounded bg-slate-800 px-2 py-0.5 text-xs font-medium text-white hover:bg-slate-700 disabled:opacity-50"
              >
                {explaining ? 'Explaining…' : 'Explain now'}
              </button>
            </div>
          ) : (
            <span className="text-xs text-slate-400">add API key to explain</span>
          )}
        </div>

        {explainError ? <p className="text-xs text-red-600">{explainError}</p> : null}
        {explanation ? (
          <div className="rounded-md border border-slate-200 bg-white p-3 text-sm">
            <div className="flex items-center justify-between">
              <span className="font-medium text-slate-800">{explanation.title}</span>
              <span className="text-xs text-slate-400">
                confidence {(explanation.confidence * 100).toFixed(0)}%
              </span>
            </div>
            <p className="mt-1 text-slate-600">{explanation.body}</p>
          </div>
        ) : (
          <Empty message="No explanation yet. Use “Explain now” (AI or deterministic fallback)." />
        )}
      </div>

      <div className="mt-3">
        <SecurityPrioritization detail={detail} />
      </div>

      <div className="mt-3">
        <RootCauseExplanation incidentId={detail.id} />
      </div>
    </Section>
  )
}
