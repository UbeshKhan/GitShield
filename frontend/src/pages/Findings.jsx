import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  Bug,
  ChevronDown,
  Download,
  FileSearch,
  Plus,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  TriangleAlert,
} from 'lucide-react'
import { api } from '../services/api.js'
import { exportReportJson } from '../lib/reportExport.js'
import { exportReportPdf } from '../lib/reportPdf.js'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import EmptyState from '../components/EmptyState.jsx'
import FindingsTable from '../components/FindingsTable.jsx'
import SeverityBadge from '../components/SeverityBadge.jsx'

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']
const SEVERITY_RANK = { critical: 0, high: 1, medium: 2, low: 3, info: 4 }

const SORTS = [
  { value: 'severity', label: 'Severity' },
  { value: 'confidence', label: 'Confidence' },
  { value: 'file', label: 'File path' },
  { value: 'title', label: 'Title' },
]

/**
 * Findings triage for one report.
 *
 * The report is chosen by `?reportId=`, else the newest report is used. Every
 * finding, count and label on this page comes from GET /reports/{id}.
 * Filtering, search and sorting run in the browser over that real list.
 */
export default function Findings() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [report, setReport] = useState(null)
  const [reportList, setReportList] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [severity, setSeverity] = useState('all')
  const [category, setCategory] = useState('all')
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState('severity')

  // Export menu: open state, a busy flag and the last export error.
  const [exportOpen, setExportOpen] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState(null)
  const exportRef = useRef(null)

  const selectedId = searchParams.get('reportId')

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      let id = selectedId
      const list = await api.listReports()
      const reports = list || []
      setReportList(reports)

      if (!id) {
        if (reports.length === 0) {
          setReport(null)
          return
        }
        id = reports[0].id
        setSearchParams({ reportId: id }, { replace: true })
      }
      setReport(await api.getReport(id))
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [selectedId, setSearchParams])

  useEffect(() => {
    load()
  }, [load])

  // Reset the filters when a different report is opened.
  useEffect(() => {
    setSeverity('all')
    setCategory('all')
    setQuery('')
  }, [selectedId])

  // Close the export menu on an outside click or Escape.
  useEffect(() => {
    if (!exportOpen) return undefined
    const onPointerDown = (event) => {
      if (exportRef.current && !exportRef.current.contains(event.target)) setExportOpen(false)
    }
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setExportOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [exportOpen])

  // Both formats are built in the browser from the report on screen.
  function runExport(format) {
    setExportError(null)
    setExportOpen(false)
    setExporting(true)
    try {
      if (format === 'json') exportReportJson(report)
      else exportReportPdf(report)
    } catch (err) {
      setExportError(`Could not export this report: ${err.message}`)
    } finally {
      setExporting(false)
    }
  }

  const findings = report?.findings || []

  const counts = useMemo(() => {
    const next = { all: findings.length }
    SEVERITIES.forEach((key) => {
      next[key] = 0
    })
    findings.forEach((finding) => {
      const key = String(finding.severity || 'info').toLowerCase()
      if (key in next) next[key] += 1
    })
    return next
  }, [findings])

  const categories = useMemo(() => {
    const set = new Set()
    findings.forEach((finding) => {
      if (finding.category) set.add(finding.category)
    })
    return [...set].sort((a, b) => a.localeCompare(b))
  }, [findings])

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = findings.filter((finding) => {
      if (severity !== 'all' && String(finding.severity || '').toLowerCase() !== severity) {
        return false
      }
      if (category !== 'all' && finding.category !== category) return false
      if (!needle) return true
      return [finding.title, finding.description, finding.file_path, finding.category]
        .filter(Boolean)
        .some((field) => String(field).toLowerCase().includes(needle))
    })

    const sorted = [...filtered]
    sorted.sort((a, b) => {
      if (sort === 'confidence') return (b.confidence || 0) - (a.confidence || 0)
      if (sort === 'file') return String(a.file_path || '').localeCompare(String(b.file_path || ''))
      if (sort === 'title') return String(a.title || '').localeCompare(String(b.title || ''))
      const rank = (SEVERITY_RANK[String(a.severity || '').toLowerCase()] ?? 9) -
        (SEVERITY_RANK[String(b.severity || '').toLowerCase()] ?? 9)
      return rank !== 0 ? rank : (b.confidence || 0) - (a.confidence || 0)
    })
    return sorted
  }, [findings, severity, category, query, sort])

  if (loading) return <LoadingState label="Loading findings…" />

  if (error)
    return (
      <ErrorState label="Could not load the report" message={error.message} onRetry={load} />
    )

  if (!report)
    return (
      <>
        <PageHeader
          eyebrow="Repository analysis"
          title="Findings"
          description="Findings are read from stored analysis reports."
        />
        <Panel>
          <EmptyState
            icon={FileSearch}
            title="No reports yet"
            message="Run an analysis first. Its findings appear here, grouped by severity and filterable by category."
            action={
              <Link to="/analysis/new" className="gs-btn gs-btn--primary gs-btn--sm">
                <Plus size={13} /> Analyze a repository
              </Link>
            }
          />
        </Panel>
      </>
    )

  const hasAiFindings = findings.some(
    (finding) => String(finding.detection_source || '').toLowerCase() === 'ai',
  )

  return (
    <>
      <PageHeader
        eyebrow="Repository analysis"
        title={report.repository}
        description={`${counts.all} finding${counts.all === 1 ? '' : 's'} in this report. Select a finding to read its evidence and suggested fix.`}
        actions={
          <>
            <label className="gs-field" style={{ gap: 4, minWidth: 230 }}>
              <span className="gs-label">Report</span>
              <select
                className="gs-select"
                value={report.id}
                onChange={(event) =>
                  setSearchParams({ reportId: event.target.value }, { replace: true })
                }
                aria-label="Select report"
              >
                {reportList.map((entry) => (
                  <option key={entry.id} value={entry.id}>
                    {entry.repository} · {new Date(entry.generated_at).toLocaleDateString()}
                  </option>
                ))}
              </select>
            </label>
            <div className="gs-export" ref={exportRef}>
              <button
                type="button"
                className="gs-btn gs-btn--ghost"
                onClick={() => setExportOpen((open) => !open)}
                aria-haspopup="menu"
                aria-expanded={exportOpen}
                disabled={exporting}
              >
                <Download size={14} /> Export Report <ChevronDown size={12} />
              </button>
              {exportOpen && (
                <div className="gs-export-menu" role="menu" aria-label="Export report">
                  <button
                    type="button"
                    role="menuitem"
                    className="gs-export-item"
                    onClick={() => runExport('pdf')}
                  >
                    <span className="gs-export-title">PDF</span>
                    <span className="gs-export-hint">Formatted security report</span>
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    className="gs-export-item"
                    onClick={() => runExport('json')}
                  >
                    <span className="gs-export-title">JSON</span>
                    <span className="gs-export-hint">Structured report data</span>
                  </button>
                </div>
              )}
            </div>
            <Link to="/analysis/new" className="gs-btn gs-btn--ghost">
              <Plus size={14} /> New analysis
            </Link>
          </>
        }
      />

      {exportError && (
        <div className="gs-alert" data-tone="bad" role="alert">
          <TriangleAlert size={15} aria-hidden="true" />
          <p>{exportError}</p>
        </div>
      )}

      <div className="gs-meta-rail">
        <Kv label="Branch" value={report.branch || 'default'} />
        <Kv label="Generated" value={new Date(report.generated_at).toLocaleString()} />
        <Kv label="Provider" value={report.ai_provider || '—'} />
        <Kv label="Commit" value={report.commit_sha ? report.commit_sha.slice(0, 7) : '—'} mono />
        <div className="gs-meta-sev">
          <span className="gs-kv-label">Top severity</span>
          <SeverityBadge severity={report.summary?.top_severity} />
        </div>
      </div>

      {(report.summary_text || report.recommendations?.length > 0) && (
        <div
          className={
            report.recommendations?.length > 0
              ? 'gs-report-summary'
              : 'gs-report-summary gs-report-summary--single'
          }
        >
          {report.summary_text && (
            <div className="gs-report-summary-main">
              <span className="gs-kv-label">Summary</span>
              <p className="gs-report-summary-text">{report.summary_text}</p>
            </div>
          )}

          {report.recommendations?.length > 0 && (
            <div className="gs-report-summary-side">
              <span className="gs-kv-label">Recommendations</span>
              <ol className="gs-numbered">
                {report.recommendations.map((recommendation, index) => (
                  <li key={`${recommendation}-${index}`}>
                    <span className="gs-numbered-index">{String(index + 1).padStart(2, '0')}</span>
                    <span>{recommendation}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      )}

      {report.ai_disclaimer && hasAiFindings && (
        <div className="gs-alert" data-tone="warn">
          <ShieldAlert size={15} aria-hidden="true" />
          <div>
            <span className="gs-alert-title">AI findings are unverified</span>
            <p>{report.ai_disclaimer}</p>
          </div>
        </div>
      )}

            <div className="gs-toolbar">
        <div className="gs-filters" role="group" aria-label="Filter by severity">
          <FilterChip active={severity === 'all'} label="All" count={counts.all} onClick={() => setSeverity('all')} />
          {SEVERITIES.map((key) => (
            <FilterChip
              key={key}
              active={severity === key}
              label={key}
              count={counts[key]}
              onClick={() => setSeverity(key)}
            />
          ))}
        </div>

        <div className="gs-toolbar-grow" />

        <div className="gs-inline-icon" style={{ flex: '1 1 200px', maxWidth: 280 }}>
          <Search size={14} aria-hidden="true" />
          <input
            className="gs-input"
            type="search"
            placeholder="Search title, file or description"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            aria-label="Search findings"
          />
        </div>

        {categories.length > 0 && (
          <select
            className="gs-select"
            style={{ width: 'auto', minWidth: 150 }}
            value={category}
            onChange={(event) => setCategory(event.target.value)}
            aria-label="Filter by category"
          >
            <option value="all">All categories</option>
            {categories.map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        )}

        <select
          className="gs-select"
          style={{ width: 'auto', minWidth: 150 }}
          value={sort}
          onChange={(event) => setSort(event.target.value)}
          aria-label="Sort findings"
        >
          {SORTS.map((option) => (
            <option key={option.value} value={option.value}>
              Sort: {option.label}
            </option>
          ))}
        </select>
      </div>

      <Panel
        title={`Findings (${visible.length}${visible.length !== counts.all ? ` of ${counts.all}` : ''})`}
        icon={Bug}
        flush
        actions={
          <span className="gs-note" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <SlidersHorizontal size={12} /> filters apply to this report
          </span>
        }
      >
        <FindingsTable findings={visible} />
      </Panel>
    </>
  )
}

function Kv({ label, value, mono }) {
  return (
    <div className="gs-kv">
      <span className="gs-kv-label">{label}</span>
      <span className={mono ? 'gs-kv-value gs-mono' : 'gs-kv-value'}>{value}</span>
    </div>
  )
}

function FilterChip({ active, label, count, onClick }) {
  return (
    <button
      type="button"
      className="gs-filter"
      data-active={active ? 'true' : 'false'}
      onClick={onClick}
      aria-pressed={active}
    >
      <span style={{ textTransform: 'capitalize' }}>{label}</span>
      <span className="gs-filter-count">{count}</span>
    </button>
  )
}
