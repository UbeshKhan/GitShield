import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { PlayCircle } from 'lucide-react'
import { api } from '../services/api.js'
import RepositoryInput from '../components/RepositoryInput.jsx'

/**
 * The "Analyze Repository" page: a form that starts an analysis run.
 *
 * On success the backend returns a run id (HTTP 202) and we navigate to the
 * progress page for it. Backend error messages are shown inline.
 */
export default function RepositoryAnalysis() {
  const navigate = useNavigate()
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)

  async function handleSubmit(payload) {
    setSubmitting(true)
    setError(null)
    try {
      const run = await api.startAnalysis({
        owner: payload.owner,
        name: payload.name,
        branch: payload.branch || undefined,
        wait: false, // start and poll — matches the backend default
      })
      navigate(`/analysis/${run.id}`)
    } catch (err) {
      setError(err)
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Start a repository analysis</h2>
        <p className="mt-1 text-sm text-slate-500">
          Paste a public GitHub repository. GitShield clones it, runs deterministic
          scanners, and an AI agent, then produces a findings report.
        </p>
      </div>

      <div className="card p-5">
        <RepositoryInput onSubmit={handleSubmit} submitting={submitting} />

        {error && (
          <div className="mt-4 rounded-md border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
            <p className="font-medium">Could not start the analysis</p>
            <p className="mt-1 text-red-300/80">{error.message}</p>
            {error.status && <p className="mt-1 text-xs text-red-400/70">HTTP {error.status}</p>}
          </div>
        )}
      </div>

      <div className="flex items-start gap-2 text-xs text-slate-500">
        <PlayCircle className="h-4 w-4 shrink-0 text-slate-600" />
        <p>
          Analyses run asynchronously on the backend. After you start one, this page is
          replaced by a live progress view that polls the server until it finishes.
        </p>
      </div>
    </div>
  )
}
