import { Link } from 'react-router-dom'
import { Activity, ArrowRight, CheckCircle2, Clock, Loader2, TriangleAlert } from 'lucide-react'

/**
 * Shows the live state of one analysis run (a backend `RunOut` object).
 *
 *   { id, owner, name, branch, status, plan, error, report_id,
 *     started_at, finished_at, created_at }
 *
 * `status` is pending | running | completed | failed | cancelled. The progress
 * bar is indeterminate on purpose: the backend does not report a percentage,
 * so we never invent one. A run only counts as finished when the backend says
 * so.
 */

const STATUS = {
  pending: { label: 'Pending', tone: 'info', icon: Clock },
  running: { label: 'Running', tone: 'warn', icon: Loader2 },
  completed: { label: 'Completed', tone: 'good', icon: CheckCircle2 },
  failed: { label: 'Failed', tone: 'critical', icon: TriangleAlert },
  cancelled: { label: 'Cancelled', tone: 'info', icon: Clock },
}

export default function AnalysisProgress({ run }) {
  const meta = STATUS[run.status] || STATUS.pending
  const inProgress = run.status === 'pending' || run.status === 'running'
  const Icon = meta.icon
  const agents = run.plan?.agents

  return (
    <section className="gs-card" aria-label="Run status">
      <header className="gs-card-head">
        <h3 className="gs-card-title">
          <Activity size={12} aria-hidden="true" />
          Run status
        </h3>
        <span className="gs-badge" data-tone={meta.tone}>
          <Icon size={10} className={inProgress ? 'gs-spin' : undefined} aria-hidden="true" />
          {meta.label}
        </span>
      </header>

      <div className="gs-run">
        <div className="gs-run-main">
          <span className="gs-eyebrow">Repository</span>
          <p className="gs-run-repo">
            {run.owner}/{run.name}
          </p>
          <p className="gs-run-meta">
            {run.branch ? <span>@{run.branch}</span> : <span>default branch</span>}
            <span>
              run <span className="gs-mono">{run.id}</span>
            </span>
          </p>

          {inProgress && (
            <div style={{ marginTop: 18 }}>
              <div className="gs-progress" role="progressbar" aria-label="Analysis in progress">
                <span />
              </div>
              <p className="gs-note" style={{ marginTop: 9 }}>
                The backend is still working on this analysis. The page updates itself.
              </p>
            </div>
          )}

          {run.status === 'failed' && run.error && (
            <div className="gs-alert" data-tone="bad" style={{ marginTop: 16 }} role="alert">
              <TriangleAlert size={13} aria-hidden="true" />
              <div>
                <span className="gs-alert-title">The analysis failed</span>
                <p>{run.error}</p>
              </div>
            </div>
          )}

          {run.status === 'completed' && run.report_id && (
            <div className="gs-run-actions">
              <Link to={`/findings?reportId=${run.report_id}`} className="gs-btn gs-btn--primary">
                View findings <ArrowRight size={12} />
              </Link>
              <Link to="/reports" className="gs-btn gs-btn--ghost">
                Reports
              </Link>
            </div>
          )}
        </div>

        <div className="gs-run-side">
          <div className="gs-run-facts">
            <div className="gs-kv">
              <span className="gs-kv-label">Started</span>
              <span className="gs-kv-value">
                {run.started_at ? new Date(run.started_at).toLocaleString() : '—'}
              </span>
            </div>
            <div className="gs-kv">
              <span className="gs-kv-label">Finished</span>
              <span className="gs-kv-value">
                {run.finished_at ? new Date(run.finished_at).toLocaleString() : '—'}
              </span>
            </div>
            <div className="gs-kv">
              <span className="gs-kv-label">Report</span>
              <span className="gs-kv-value">
                {run.report_id ? (
                  <Link to={`/findings?reportId=${run.report_id}`} className="gs-card-link">
                    open report <ArrowRight size={10} />
                  </Link>
                ) : (
                  'not written yet'
                )}
              </span>
            </div>

            {Array.isArray(agents) && agents.length > 0 && (
              <div className="gs-kv">
                <span className="gs-kv-label">Analysis plan</span>
                <div className="gs-sublist" style={{ marginTop: 4 }}>
                  {agents.map((agent, index) => (
                    <span className="gs-chip" key={`${agent}-${index}`}>
                      {agent}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
