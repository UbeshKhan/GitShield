import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { FileText, Plus, Info } from 'lucide-react'
import { api } from '../services/api.js'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import ReportCard from '../components/ReportCard.jsx'
import SeverityBadge from '../components/SeverityBadge.jsx'

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']

export default function Reports() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [reports, setReports] = useState([])

  // Inline "Details" expansion for one report at a time.
  const [expandedId, setExpandedId] = useState(null)
  const [expandedReport, setExpandedReport] = useState(null)
  const [detailsLoading, setDetailsLoading] = useState(false)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      setReports((await api.listReports()) || [])
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  async function toggleDetails(id) {
    if (expandedId === id) {
      setExpandedId(null)
      setExpandedReport(null)
      return
    }
    setExpandedId(id)
    setDetailsLoading(true)
    try {
      setExpandedReport(await api.getReport(id))
    } finally {
      setDetailsLoading(false)
    }
  }

  if (loading) return <LoadingState label="Loading reports…" />

  if (error)
    return (
      <div className="mx-auto max-w-xl">
        <ErrorState label="Could not load reports" message={error.message} onRetry={load} />
      </div>
    )

  if (reports.length === 0)
    return (
      <div className="mx-auto flex max-w-xl flex-col items-center gap-4 py-12 text-center">
        <div className="grid h-12 w-12 place-items-center rounded-lg bg-ink-800 text-accent">
          <FileText className="h-6 w-6" />
        </div>
        <p className="text-sm text-slate-400">
          No reports yet. Run an analysis to generate one.
        </p>
        <Link to="/analysis/new" className="btn-primary">
          <Plus className="h-4 w-4" /> Analyze a repository
        </Link>
      </div>
    )

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="text-lg font-semibold text-slate-100">Analysis reports</h2>
        <p className="text-sm text-slate-500">
          {reports.length} report{reports.length === 1 ? '' : 's'}, most recent first.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {reports.map((r) => (
          <div key={r.id} className="flex flex-col gap-3">
            <ReportCard report={r} onViewDetails={() => toggleDetails(r.id)} />

            {expandedId === r.id && (
              <div className="card flex flex-col gap-3 p-4">
                {detailsLoading || !expandedReport ? (
                  <p className="text-xs text-slate-500">Loading details…</p>
                ) : (
                  <>
                    {expandedReport.summary_text && (
                      <p className="text-sm leading-relaxed text-slate-300">
                        {expandedReport.summary_text}
                      </p>
                    )}

                    {expandedReport.summary?.by_severity && (
                      <div className="flex flex-wrap gap-2">
                        {SEVERITIES.map((s) => {
                          const n = expandedReport.summary.by_severity[s] || 0
                          return n > 0 ? (
                            <span key={s} className="flex items-center gap-1.5 text-xs">
                              <SeverityBadge severity={s} /> {n}
                            </span>
                          ) : null
                        })}
                      </div>
                    )}

                    {expandedReport.recommendations?.length > 0 && (
                      <div>
                        <p className="field-label">Recommendations</p>
                        <ul className="flex flex-col gap-1.5">
                          {expandedReport.recommendations.map((rec, i) => (
                            <li key={i} className="flex items-start gap-2 text-sm text-slate-300">
                              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
                              <span>{rec}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
