import { Link } from 'react-router-dom'
import {
  Clock,
  CheckCircle2,
  XCircle,
  ChevronRight,
  LoaderCircle,
} from 'lucide-react'

/**
 * Shows the live state of one analysis run (a backend `RunOut` object).
 *
 *   { id, owner, name, branch, status, plan, error, report_id,
 *     started_at, finished_at, created_at }
 *
 * `status` is one of: pending | running | completed | failed | cancelled.
 *
 * We only ever show "in progress" while the backend actually reports
 * `pending`/`running`. We never invent a percentage, and we only claim the
 * analysis is complete once the backend says `completed` AND hands back a
 * `report_id`.
 */

const STATUS_META = {
  pending: { label: 'Pending', icon: Clock, color: 'text-slate-400' },
  running: { label: 'Running', icon: LoaderCircle, color: 'text-accent' },
  completed: { label: 'Completed', icon: CheckCircle2, color: 'text-accent' },
  failed: { label: 'Failed', icon: XCircle, color: 'text-red-400' },
  cancelled: { label: 'Cancelled', icon: XCircle, color: 'text-slate-400' },
}

export default function AnalysisProgress({ run }) {
  const meta = STATUS_META[run.status] || STATUS_META.pending
  const InProgress = run.status === 'pending' || run.status === 'running'
  const Icon = meta.icon
  const agents = run.plan?.agents

  return (
    <div className="card flex flex-col gap-5 p-5">
      {/* Title row: repo + status. */}
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="truncate font-semibold text-slate-100">
            {run.owner}/{run.name}
            {run.branch ? ` @ ${run.branch}` : ''}
          </p>
          <p className="mt-1 font-mono text-xs text-slate-500">
            analysis&nbsp;id&nbsp;·&nbsp;{run.id?.length > 12 ? `${run.id.slice(0, 12)}…` : run.id}
          </p>
        </div>
        <span className={`inline-flex shrink-0 items-center gap-2 text-sm font-medium ${meta.color}`}>
          <Icon className={`h-4 w-4 ${InProgress ? 'animate-spin' : ''}`} />
          {meta.label}
        </span>
      </div>

      {/* Indeterminate progress — only shown while genuinely in progress. */}
      {InProgress && (
        <div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink-800">
            <div className="h-full w-1/3 animate-[progress_1.2s_ease-in-out_infinite] rounded-full bg-accent-500" />
          </div>
          <p className="mt-2 text-xs text-slate-500">
            In progress — the backend is still working on this analysis.
          </p>
        </div>
      )}

      {/* Plan: the analysis steps the backend scheduled. */}
      {Array.isArray(agents) && agents.length > 0 && (
        <div>
          <p className="field-label">Analysis plan</p>
          <ul className="flex flex-wrap gap-2">
            {agents.map((a, i) => (
              <li
                key={i}
                className="rounded border border-ink-700 bg-ink-900 px-2 py-1 text-xs text-slate-300"
              >
                {a}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Timeline. */}
      <div className="grid grid-cols-2 gap-4 text-xs text-slate-500">
        <div>
          <span className="text-slate-600">Started</span>
          <p className="mt-0.5 text-slate-400">
            {run.started_at ? new Date(run.started_at).toLocaleString() : '—'}
          </p>
        </div>
        <div>
          <span className="text-slate-600">Finished</span>
          <p className="mt-0.5 text-slate-400">
            {run.finished_at ? new Date(run.finished_at).toLocaleString() : '—'}
          </p>
        </div>
      </div>

      {/* Failure detail. */}
      {run.status === 'failed' && run.error && (
        <div className="rounded-md border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
          {run.error}
        </div>
      )}

      {/* Done: jump to the findings. */}
      {run.status === 'completed' && run.report_id && (
        <Link
          to={`/findings?reportId=${run.report_id}`}
          className="btn-primary w-full sm:w-auto"
        >
          View findings <ChevronRight className="h-4 w-4" />
        </Link>
      )}
    </div>
  )
}
