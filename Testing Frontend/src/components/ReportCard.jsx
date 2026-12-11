import { Link } from 'react-router-dom'
import { FileText, ChevronRight } from 'lucide-react'
import SeverityBadge from './SeverityBadge.jsx'

/**
 * A card for one report *entry* (the summary object from GET /reports).
 *
 * Entry shape:
 *   { id, repository, branch, commit_sha, generated_at,
 *     ai_provider, total_findings, top_severity }
 *
 * Links out to the findings page scoped to this report.
 */
export default function ReportCard({ report, onViewDetails }) {
  return (
    <div className="card flex flex-col gap-4 p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-ink-800 text-accent">
            <FileText className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <Link
              to={`/findings?reportId=${report.id}`}
              className="truncate font-semibold text-slate-100 hover:text-accent"
            >
              {report.repository}
            </Link>
            <p className="mt-0.5 text-xs text-slate-500">
              {report.branch && <>branch <code className="text-slate-400">{report.branch}</code> · </>}
              provider <span className="text-slate-400">{report.ai_provider}</span>
              {report.commit_sha && (
                <> · commit <code className="text-slate-400">{report.commit_sha.slice(0, 7)}</code></>
              )}
            </p>
          </div>
        </div>
        {report.top_severity && <SeverityBadge severity={report.top_severity} />}
      </div>

      <div className="flex items-center justify-between text-sm text-slate-400">
        <span>
          <span className="text-lg font-semibold text-slate-100">{report.total_findings}</span>{' '}
          findings
        </span>
        <span className="text-xs">{new Date(report.generated_at).toLocaleString()}</span>
      </div>

      <div className="flex items-center gap-2">
        <Link
          to={`/findings?reportId=${report.id}`}
          className="btn-ghost flex-1"
          aria-label="View findings for this report"
        >
          View findings <ChevronRight className="h-4 w-4" />
        </Link>
        {onViewDetails && (
          <button onClick={onViewDetails} className="btn-ghost" aria-label="Show report details">
            Details
          </button>
        )}
      </div>
    </div>
  )
}
