import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bug, Info, Plus, FileSearch } from 'lucide-react'
import { api } from '../services/api.js'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import FindingsTable from '../components/FindingsTable.jsx'
import SeverityBadge from '../components/SeverityBadge.jsx'

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']

export default function Findings() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [filter, setFilter] = useState('all')

  // Resolve which report to show: the ?reportId= param, else the most recent.
  async function load() {
    setLoading(true)
    setError(null)
    try {
      let id = searchParams.get('reportId')
      if (!id) {
        const list = await api.listReports()
        if (!list || list.length === 0) {
          setReport(null) // no reports at all
          setLoading(false)
          return
        }
        id = list[0].id // list is most-recent-first
        setSearchParams({ reportId: id }, { replace: true })
      }
      const rep = await api.getReport(id)
      setReport(rep)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => {
    load()
  }, [searchParams])

  const counts = useMemo(() => {
    const c = { all: report?.findings?.length || 0 }
    SEVERITIES.forEach((s) => (c[s] = 0))
    ;(report?.findings || []).forEach((f) => {
      const k = String(f.severity || 'info').toLowerCase()
      if (k in c) c[k] += 1
    })
    return c
  }, [report])

  const visible = useMemo(() => {
    if (!report) return []
    if (filter === 'all') return report.findings || []
    const key = filter.toLowerCase()
    return (report.findings || []).filter(
      (f) => String(f.severity || '').toLowerCase() === key,
    )
  }, [report, filter])

  const hasAiFindings = useMemo(
    () =>
      (report?.findings || []).some(
        (f) => String(f.detection_source || '').toLowerCase() === 'ai',
      ),
    [report],
  )

  if (loading) return <LoadingState label="Loading findings…" />

  if (error)
    return (
      <div className="mx-auto max-w-xl">
        <ErrorState
          label="Could not load the report"
          message={error.message}
          onRetry={load}
        />
      </div>
    )

  if (!report)
    return (
      <div className="mx-auto flex max-w-xl flex-col items-center gap-4 py-12 text-center">
        <div className="grid h-12 w-12 place-items-center rounded-lg bg-ink-800 text-accent">
          <FileSearch className="h-6 w-6" />
        </div>
        <p className="text-sm text-slate-400">There are no analysis reports yet.</p>
        <Link to="/analysis/new" className="btn-primary">
          <Plus className="h-4 w-4" /> Analyze a repository
        </Link>
      </div>
    )

  return (
    <div className="flex flex-col gap-6">
      {/* Report header. */}
      <div className="card p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">{report.repository}</h2>
            <p className="mt-1 text-xs text-slate-500">
              {report.branch && <>branch <code className="text-slate-400">{report.branch}</code> · </>}
              generated {new Date(report.generated_at).toLocaleString()} · provider{' '}
              {report.ai_provider}
            </p>
          </div>
          <SeverityBadge severity={report.summary?.top_severity} />
        </div>

        {report.summary_text && (
          <p className="mt-4 text-sm leading-relaxed text-slate-300">{report.summary_text}</p>
        )}

        {report.recommendations?.length > 0 && (
          <div className="mt-4">
            <p className="field-label">Recommendations</p>
            <ul className="flex flex-col gap-2">
              {report.recommendations.map((rec, i) => (
                <li key={i} className="flex items-start gap-2 text-sm text-slate-300">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
                  <span>{rec}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* AI disclaimer — only shown when the report actually contains AI findings. */}
      {report.ai_disclaimer && hasAiFindings && (
        <div className="rounded-lg border border-purple-500/30 bg-purple-500/10 p-3 text-xs text-purple-300">
          <Info className="mr-1 inline h-4 w-4 align-[-3px]" />
          {report.ai_disclaimer}
        </div>
      )}

      {/* Severity filters. */}
      <div>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Bug className="h-4 w-4 text-slate-500" />
          <span className="text-sm font-medium text-slate-300">Findings</span>
          <span className="text-xs text-slate-500">({counts.all})</span>

          <div className="ml-auto flex flex-wrap gap-1.5">
            <FilterTab active={filter === 'all'} label="All" count={counts.all} onClick={() => setFilter('all')} />
            {SEVERITIES.map((s) => (
              <FilterTab
                key={s}
                active={filter === s}
                label={s}
                count={counts[s]}
                onClick={() => setFilter(s)}
              />
            ))}
          </div>
        </div>

        <FindingsTable findings={visible} />
      </div>
    </div>
  )
}

// A small tab-style filter chip.
function FilterTab({ active, label, count, onClick }) {
  return (
    <button
      onClick={onClick}
      className={`rounded-full border px-2.5 py-1 text-xs capitalize transition-colors ${
        active
          ? 'border-accent/50 bg-accent/15 text-accent'
          : 'border-ink-700 bg-ink-900 text-slate-400 hover:text-slate-200'
      }`}
    >
      {label} <span className="text-slate-500">{count}</span>
    </button>
  )
}
