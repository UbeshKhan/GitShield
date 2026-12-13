import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Clock, Plus } from 'lucide-react'
import { api } from '../services/api.js'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import ProgressCard from '../components/AnalysisProgress.jsx'

const POLL_MS = 2500
const MAX_POLLS = 120 // ~5 minutes, then polling pauses instead of running forever

const TERMINAL = ['completed', 'failed', 'cancelled']

/**
 * Live analysis run.
 *
 * Loads GET /analysis/{id}, then polls every 2.5s while the backend reports
 * `pending` or `running`. Polling stops on a terminal status, after MAX_POLLS
 * attempts, or when the page unmounts. The state shown is always the backend's.
 */
export default function AnalysisProgress() {
  const { analysisId } = useParams()
  const [run, setRun] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [pollExhausted, setPollExhausted] = useState(false)
  const [lastUpdated, setLastUpdated] = useState(null)

  const pollsRef = useRef(0)
  const timerRef = useRef(null)
  const pollingRef = useRef(false)

  const load = useCallback(async () => {
    try {
      const result = await api.getAnalysis(analysisId)
      setRun(result)
      setError(null)
      setLastUpdated(new Date())
      return result
    } catch (err) {
      if (err && err.status === 404) {
        setError({ message: 'Analysis not found. It may have been cleared.', notFound: true })
      } else {
        setError(err)
      }
      return null
    }
  }, [analysisId])

  const stopPolling = useCallback(() => {
    pollingRef.current = false
    if (timerRef.current) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
  }, [])

  const startPolling = useCallback(() => {
    if (pollingRef.current) return
    pollingRef.current = true
    setPollExhausted(false)

    async function tick() {
      const result = await load()
      if (!pollingRef.current) return
      if (!result) return
      pollsRef.current += 1
      if (TERMINAL.includes(result.status) || pollsRef.current >= MAX_POLLS) {
        stopPolling()
        if (pollsRef.current >= MAX_POLLS && !TERMINAL.includes(result.status)) {
          setPollExhausted(true)
        }
        return
      }
      timerRef.current = setTimeout(tick, POLL_MS)
    }

    tick()
  }, [load, stopPolling])

  useEffect(() => {
    let alive = true
    setLoading(true)

    async function first() {
      const result = await load()
      if (!alive) return
      setLoading(false)
      if (result && !TERMINAL.includes(result.status)) startPolling()
    }

    first()
    return () => {
      alive = false
      stopPolling()
    }
  }, [load, startPolling, stopPolling])

  if (loading) return <LoadingState label="Loading analysis…" />

  if (error)
    return (
      <>
        <PageHeader
          eyebrow="Repository analysis"
          title={error.notFound ? 'Analysis not found' : 'Analysis unavailable'}
          description={error.message}
          actions={
            <Link to="/analysis/new" className="gs-btn gs-btn--primary">
              <Plus size={15} /> New analysis
            </Link>
          }
        />
        {!error.notFound && <ErrorState label="Could not reach the backend" message={error.message} onRetry={load} />}
      </>
    )

  return (
    <>
      <PageHeader
        eyebrow="Repository analysis"
        title="Analysis run"
        description="This view follows the run on the backend. It stops updating once the run reaches a final state."
        actions={
          <Link to="/analysis/new" className="gs-btn gs-btn--ghost">
            <Plus size={14} /> New analysis
          </Link>
        }
      />

      <ProgressCard run={run} />

      {pollExhausted && (
        <div className="gs-alert" data-tone="warn">
          <Clock size={15} aria-hidden="true" />
          <div>
            <span className="gs-alert-title">Still running — polling paused</span>
            <p>The analysis is taking longer than expected. Resume when you want to check again.</p>
            <button
              type="button"
              className="gs-btn gs-btn--ghost gs-btn--sm"
              style={{ marginTop: 10 }}
              onClick={() => {
                pollsRef.current = 0
                startPolling()
              }}
            >
              Resume polling
            </button>
          </div>
        </div>
      )}

      <Panel title="Run details" icon={Clock}>
        <div className="gs-spec">
          <div className="gs-spec-row">
            <span className="gs-spec-label">Run id</span>
            <span className="gs-spec-value gs-mono">{run.id}</span>
          </div>
          <div className="gs-spec-row">
            <span className="gs-spec-label">Repository</span>
            <span className="gs-spec-value">{`${run.owner}/${run.name}`}</span>
          </div>
          <div className="gs-spec-row">
            <span className="gs-spec-label">Branch</span>
            <span className="gs-spec-value gs-mono">{run.branch || 'default'}</span>
          </div>
          <div className="gs-spec-row">
            <span className="gs-spec-label">Last checked</span>
            <span className="gs-spec-value">
              {lastUpdated ? lastUpdated.toLocaleTimeString() : '—'}
            </span>
          </div>
        </div>
        <p className="gs-note">
          Finished analyses stay in the Reports page. Open a report to read its findings.
        </p>
      </Panel>
    </>
  )
}
