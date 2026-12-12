import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { Link } from 'react-router-dom'
import { Clock } from 'lucide-react'
import { api } from '../services/api.js'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import ProgressCard from '../components/AnalysisProgress.jsx'

const POLL_MS = 2500
const MAX_POLLS = 120 // ~5 minutes at 2.5s, then we stop to avoid polling forever

const TERMINAL = ['completed', 'failed', 'cancelled']

/**
 * The "Analysis Progress" page.
 *
 * Loads the run, then polls GET /analysis/{id} every 2.5s while the status is
 * `pending` or `running`. Polling stops on any terminal status, after MAX_POLLS
 * attempts, or when the component unmounts.
 *
 * The status shown is ALWAYS what the backend reports — we never estimate
 * progress or claim completion ourselves.
 */
export default function AnalysisProgress() {
  const { analysisId } = useParams()
  const [run, setRun] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null) // not-found / network error
  const [pollExhausted, setPollExhausted] = useState(false)
  const [lastUpdated, setLastUpdated] = useState(null)

  const pollsRef = useRef(0)
  const timerRef = useRef(null)

  const load = useCallback(async () => {
    try {
      const r = await api.getAnalysis(analysisId)
      setRun(r)
      setError(null)
      setLastUpdated(new Date())
      return r
    } catch (err) {
      if (err && err.status === 404) {
        setError({ message: 'Analysis not found. It may have been cleared.', notFound: true })
      } else {
        setError(err)
      }
      return null
    }
  }, [analysisId])

  // A single recursive timer drives the polling. The `polling` guard ref makes
  // sure we never run two loops at once (e.g. if the user hammers "Resume").
  const pollingRef = useRef(false)

  const stopPolling = () => {
    pollingRef.current = false
    if (timerRef.current) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
  }

  const startPolling = useCallback(() => {
    if (pollingRef.current) return
    pollingRef.current = true
    setPollExhausted(false)

    async function tick() {
      const r = await load()
      // A new loop may have started (or this one was stopped).
      if (!pollingRef.current) return
      if (!r) return // error / not found already recorded above
      pollsRef.current += 1
      if (TERMINAL.includes(r.status) || pollsRef.current >= MAX_POLLS) {
        stopPolling()
        if (pollsRef.current >= MAX_POLLS && !TERMINAL.includes(r.status)) {
          setPollExhausted(true)
        }
        return
      }
      timerRef.current = setTimeout(tick, POLL_MS)
    }

    tick()
  }, [load])

  // Initial fetch + start polling. Clean up on unmount.
  useEffect(() => {
    let alive = true
    setLoading(true)

    async function first() {
      const r = await load()
      if (!alive) return
      setLoading(false)
      if (r && !TERMINAL.includes(r.status)) startPolling()
      else if (r && pollsRef.current >= MAX_POLLS) setPollExhausted(true)
    }

    first()
    return () => {
      alive = false
      stopPolling()
    }
  }, [load, startPolling])

  if (loading) return <LoadingState label="Loading analysis…" />

  if (error)
    return (
      <div className="mx-auto flex max-w-xl flex-col gap-4">
        <ErrorState
          label={error.notFound ? 'Analysis not found' : 'Could not reach the backend'}
          message={error.message}
          onRetry={error.notFound ? undefined : load}
        />
        {!error.notFound && (
          <p className="text-center text-xs text-slate-500">
            You can also start a fresh analysis from the{' '}
            <Link to="/analysis/new" className="text-accent hover:underline">
              Analyze Repository
            </Link>{' '}
            page.
          </p>
        )}
      </div>
    )

  const isTerminal = TERMINAL.includes(run.status)

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-4">
      <ProgressCard run={run} />

      {/* Manual re-check when we stopped polling but the run isn't terminal yet. */}
      {pollExhausted && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-yellow-500/30 bg-yellow-500/10 p-3 text-sm text-yellow-300">
          <span className="flex items-center gap-2">
            <Clock className="h-4 w-4" />
            Still running — polling paused. The analysis may take longer than expected.
          </span>
          <button
            onClick={() => {
              pollsRef.current = 0
              startPolling()
            }}
            className="btn-ghost shrink-0"
          >
            Resume polling
          </button>
        </div>
      )}

      {isTerminal && (
        <p className="text-xs text-slate-500">
          Last updated {lastUpdated ? lastUpdated.toLocaleTimeString() : '—'}.
        </p>
      )}
    </div>
  )
}
