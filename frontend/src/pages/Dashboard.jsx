import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  ArrowRight,
  Bug,
  Clock,
  FileText,
  GitBranch,
  Plus,
  Radar,
  ScrollText,
  SearchCode,
  ShieldAlert,
} from 'lucide-react'
import { api } from '../services/api.js'
import { getDashboardSummary } from '../features/log-security/services/api'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import EmptyState from '../components/EmptyState.jsx'
import SeverityBadge from '../components/SeverityBadge.jsx'

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']

const SEV_COLOR = {
  critical: '#ff7a85',
  high: '#ffa14d',
  medium: '#f5c451',
  low: '#7cb7ff',
  info: '#6b6b73',
}

/**
 * Security operations overview.
 *
 * Every number on this page comes from the backend:
 *   - analysis history and finding totals from GET /reports
 *   - the severity breakdown from the summaries of those reports
 *   - LogGuard incident counts from GET /api/v1/dashboard/summary
 *
 * Nothing is estimated. When a source is empty or unreachable the section says
 * so instead of showing a placeholder number.
 *
 * The composition is deliberately mixed: one metric rail, one dense table,
 * a severity ledger, a status block, a bar chart and a timeline. Each block
 * uses the structure its data deserves instead of repeating one card shape.
 */
export default function Dashboard() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [health, setHealth] = useState(null)
  const [meta, setMeta] = useState(null)
  const [reports, setReports] = useState([])
  const [severityTotals, setSeverityTotals] = useState(null)
  const [logguard, setLogguard] = useState({ state: 'loading', data: null })

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [healthResult, metaResult, list] = await Promise.all([
        api.health(),
        api.meta().catch(() => null),
        api.listReports(),
      ])
      setHealth(healthResult)
      setMeta(metaResult)
      const reportList = list || []
      setReports(reportList)

      // The severity breakdown lives on each full report. allSettled keeps the
      // page useful when one report cannot be read.
      if (reportList.length > 0) {
        const settled = await Promise.allSettled(reportList.map((report) => api.getReport(report.id)))
        const totals = { critical: 0, high: 0, medium: 0, low: 0, info: 0 }
        let anyData = false
        settled.forEach((result) => {
          if (result.status !== 'fulfilled' || !result.value?.summary?.by_severity) return
          anyData = true
          SEVERITIES.forEach((severity) => {
            totals[severity] += result.value.summary.by_severity[severity] || 0
          })
        })
        setSeverityTotals(anyData ? totals : null)
      } else {
        setSeverityTotals(null)
      }
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  // LogGuard is a separate API surface. A failure here must not blank the page.
  useEffect(() => {
    let alive = true
    getDashboardSummary()
      .then((data) => alive && setLogguard({ state: 'ready', data }))
      .catch(() => alive && setLogguard({ state: 'unavailable', data: null }))
    return () => {
      alive = false
    }
  }, [])

  const stats = useMemo(() => {
    const totalFindings = reports.reduce((sum, report) => sum + (report.total_findings || 0), 0)
    const urgent = severityTotals ? severityTotals.critical + severityTotals.high : null
    return { totalFindings, urgent }
  }, [reports, severityTotals])

  const recent = reports.slice(0, 7)
  const latest = reports[0]

  // Oldest-to-newest so the bars read like a timeline.
  const trend = useMemo(
    () =>
      [...reports]
        .sort((a, b) => new Date(a.generated_at) - new Date(b.generated_at))
        .slice(-12),
    [reports],
  )
  const trendMax = trend.reduce((max, report) => Math.max(max, report.total_findings || 0), 0)

  const activity = useMemo(
    () =>
      [...reports]
        .sort((a, b) => new Date(b.generated_at) - new Date(a.generated_at))
        .slice(0, 5),
    [reports],
  )

  if (loading) return <LoadingState label="Loading security overview…" />

  if (error)
    return (
      <ErrorState label="Could not load the overview" message={error.message} onRetry={load} />
    )

  const backendUp = health?.status === 'ok'

  return (
    <>
      <PageHeader
        eyebrow="Security overview"
        title="Security operations"
        description="Repository findings, scan history and LogGuard pipeline health, read live from the backend. Open a report to triage its findings."
        actions={
          <>
            <Link to="/reports" className="gs-btn gs-btn--ghost">
              <FileText size={13} /> All reports
            </Link>
            <Link to="/analysis/new" className="gs-btn gs-btn--primary">
              <Plus size={13} /> Analyze a repository
            </Link>
          </>
        }
      />

      {/* The four numbers that answer "where do I stand" share one rail. */}
      <div className="gs-metrics">
        <Metric
          icon={Radar}
          label="Analyses stored"
          value={reports.length}
          hint={reports.length === 0 ? 'no report yet' : `latest ${formatDay(latest.generated_at)}`}
        />
        <Metric
          icon={Bug}
          label="Findings"
          value={stats.totalFindings}
          hint="summed across every stored report"
        />
        <Metric
          icon={ShieldAlert}
          label="Critical + high"
          value={stats.urgent === null ? 'n/a' : stats.urgent}
          tone={stats.urgent > 0 ? 'bad' : stats.urgent === 0 ? 'good' : 'muted'}
          hint={stats.urgent === null ? 'no severity breakdown yet' : 'from stored summaries'}
        />
        <Metric
          icon={Activity}
          label="Backend"
          value={backendUp ? 'Online' : 'Offline'}
          tone={backendUp ? 'good' : 'bad'}
          hint={health?.version ? `version ${health.version}` : 'GET /health'}
        />
      </div>

      <div className="gs-grid gs-grid--main">
        <div className="gs-stack">
          <Panel
            title="Recent scans"
            icon={Radar}
            flush
            actions={
              <Link to="/reports" className="gs-card-link">
                All reports <ArrowRight size={11} />
              </Link>
            }
          >
            {recent.length === 0 ? (
              <EmptyState
                icon={SearchCode}
                title="No analyses yet"
                message="Start a scan of a GitHub repository. The finished report appears here and on the Reports page."
                action={
                  <Link to="/analysis/new" className="gs-btn gs-btn--primary gs-btn--sm">
                    <Plus size={12} /> Analyze a repository
                  </Link>
                }
              />
            ) : (
              <div className="gs-table-scroll">
                <table className="gs-table">
                  <thead>
                    <tr>
                      <th>Repository</th>
                      <th>Branch</th>
                      <th>Generated</th>
                      <th className="gs-cell-num">Findings</th>
                      <th>Top severity</th>
                      <th aria-label="Open" />
                    </tr>
                  </thead>
                  <tbody>
                    {recent.map((report) => (
                      <tr key={report.id}>
                        <td>
                          <Link to={`/findings?reportId=${report.id}`} className="gs-report-name">
                            {report.repository}
                          </Link>
                        </td>
                        <td className="gs-mono">{report.branch || '—'}</td>
                        <td className="gs-mono">{formatStamp(report.generated_at)}</td>
                        <td className="gs-cell-num">{report.total_findings}</td>
                        <td>
                          <SeverityBadge severity={report.top_severity} />
                        </td>
                        <td className="gs-cell-num">
                          <Link
                            to={`/findings?reportId=${report.id}`}
                            className="gs-card-link"
                            aria-label={`Open findings for ${report.repository}`}
                          >
                            Open <ArrowRight size={11} />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel
            title="Findings per analysis"
            icon={Activity}
            actions={<span className="gs-note">last {trend.length || 0} stored reports</span>}
          >
            {trend.length < 2 ? (
              <EmptyState
                title="Not enough history"
                message="Run a second analysis to compare finding counts over time. Only stored reports are charted."
              />
            ) : (
              <>
                <div className="gs-bars">
                  {trend.map((report) => (
                    <div
                      className="gs-bar-col"
                      key={report.id}
                      title={`${report.repository} · ${new Date(report.generated_at).toLocaleString()} · ${report.total_findings} findings`}
                    >
                      <span className="gs-bar-value">
                        {report.total_findings > 0 ? report.total_findings : ''}
                      </span>
                      {report.total_findings > 0 && (
                        <span
                          className="gs-bar"
                          style={{
                            height: `${Math.max(
                              3,
                              Math.round(((report.total_findings || 0) / Math.max(1, trendMax)) * 80),
                            )}px`,
                          }}
                          aria-hidden="true"
                        />
                      )}
                      <span className="gs-bar-label">{formatShortDay(report.generated_at)}</span>
                    </div>
                  ))}
                </div>
                <p className="gs-note" style={{ marginTop: 10 }}>
                  Oldest first. Hover a bar to read the repository, date and finding count.
                </p>
              </>
            )}
          </Panel>
        </div>

        <div className="gs-stack">
          <Panel title="Severity distribution" icon={ShieldAlert}>
            {!severityTotals ? (
              <EmptyState
                title="No severity data"
                message="Severity counts appear after a report stores its summary breakdown."
              />
            ) : (
              <SeverityLedger totals={severityTotals} />
            )}
          </Panel>

          <Panel
            title="LogGuard"
            icon={ScrollText}
            flush
            actions={
              <Link to="/log-security" className="gs-card-link">
                Open <ArrowRight size={11} />
              </Link>
            }
          >
            {logguard.state === 'loading' ? (
              <p className="gs-note" style={{ padding: 16 }}>
                Loading LogGuard summary…
              </p>
            ) : logguard.state === 'unavailable' || !logguard.data ? (
              <div style={{ padding: 16 }}>
                <div className="gs-alert" data-tone="warn">
                  <Activity size={13} aria-hidden="true" />
                  <div>
                    <span className="gs-alert-title">Summary unavailable</span>
                    <p>The LogGuard API did not answer. The Log Security page has the full view.</p>
                  </div>
                </div>
              </div>
            ) : (
              <div className="gs-status-grid">
                <StatusRow
                  label="Total incidents"
                  value={logguard.data.total_incidents}
                  tone="muted"
                />
                <StatusRow
                  label="Open"
                  value={logguard.data.open_incidents}
                  tone={logguard.data.open_incidents > 0 ? 'warn' : 'muted'}
                />
                <StatusRow
                  label="High priority"
                  value={logguard.data.high_priority}
                  tone={logguard.data.high_priority > 0 ? 'bad' : 'muted'}
                />
              </div>
            )}
          </Panel>

          <Panel title="Workspace" icon={GitBranch}>
            <div className="gs-spec">
              <SpecRow label="Provider" value={meta?.ai_provider || health?.ai_provider || '—'} />
              <SpecRow label="Model" value={meta?.ai_model || '—'} mono />
              <SpecRow label="Database" value={health?.database_ok ? 'connected' : 'unavailable'} />
              <SpecRow label="Access" value="read-only" />
            </div>
          </Panel>
        </div>
      </div>

      <div className="gs-grid gs-grid--2">
        <Panel title="Latest report" icon={FileText}>
          {!latest ? (
            <EmptyState
              title="No report to show"
              message="A report is written when an analysis finishes. Start one with a public GitHub repository."
              action={
                <Link to="/analysis/new" className="gs-btn gs-btn--primary gs-btn--sm">
                  <Plus size={12} /> Analyze a repository
                </Link>
              }
            />
          ) : (
            <div className="gs-latest">
              <div className="gs-latest-main">
                <span className="gs-eyebrow">Most recent scan</span>
                <Link to={`/findings?reportId=${latest.id}`} className="gs-latest-repo">
                  {latest.repository}
                </Link>
                <div className="gs-latest-meta">
                  <span>{latest.branch ? `branch ${latest.branch}` : 'default branch'}</span>
                  <span>{latest.ai_provider || 'provider —'}</span>
                  <span>{formatStamp(latest.generated_at)}</span>
                </div>
                <div className="gs-latest-actions">
                  <Link
                    to={`/findings?reportId=${latest.id}`}
                    className="gs-btn gs-btn--ghost gs-btn--sm"
                  >
                    Triage findings <ArrowRight size={11} />
                  </Link>
                  <Link to="/reports" className="gs-card-link">
                    Report archive <ArrowRight size={11} />
                  </Link>
                </div>

                <div className="gs-latest-facts">
                  <div>
                    <span className="gs-kv-label">Report id</span>
                    <span className="gs-mono">{latest.id}</span>
                  </div>
                  <div>
                    <span className="gs-kv-label">Generator</span>
                    <span className="gs-mono">{latest.ai_provider || '—'}</span>
                  </div>
                  <div>
                    <span className="gs-kv-label">Stored</span>
                    <span className="gs-mono">{formatStamp(latest.generated_at)}</span>
                  </div>
                </div>
              </div>

              <div className="gs-latest-side">
                <div className="gs-latest-count">
                  <span className="gs-latest-value">{latest.total_findings}</span>
                  <span className="gs-latest-caption">findings</span>
                </div>
                <div className="gs-latest-sev">
                  <span className="gs-kv-label">Top severity</span>
                  <SeverityBadge severity={latest.top_severity} />
                </div>
              </div>
            </div>
          )}
        </Panel>

        <Panel title="Recent activity" icon={Clock} actions={<span className="gs-note">stored runs</span>}>
          {activity.length === 0 ? (
            <EmptyState
              title="No activity yet"
              message="Each finished analysis is recorded here with the time the backend stored it."
            />
          ) : (
            <ol className="gs-timeline">
              {activity.map((report) => (
                <li className="gs-timeline-row" key={report.id}>
                  <span className="gs-timeline-time">{formatClock(report.generated_at)}</span>
                  <span className="gs-timeline-dot" aria-hidden="true" />
                  <span className="gs-timeline-body">
                    <Link to={`/findings?reportId=${report.id}`} className="gs-timeline-title">
                      {report.repository}
                    </Link>
                    <span className="gs-timeline-meta">
                      {report.total_findings} finding{report.total_findings === 1 ? '' : 's'}
                      {report.top_severity ? ` · ${report.top_severity}` : ''}
                    </span>
                  </span>
                  <span className="gs-timeline-date">{formatDay(report.generated_at)}</span>
                </li>
              ))}
            </ol>
          )}
        </Panel>
      </div>
    </>
  )
}

function Metric({ icon: Icon, label, value, hint, tone = 'default' }) {
  return (
    <div>
      <div className="gs-metric-top">
        <span className="gs-metric-label">{label}</span>
        {Icon && (
          <span className="gs-metric-icon">
            <Icon size={12} aria-hidden="true" />
          </span>
        )}
      </div>
      <p className="gs-metric-value" data-tone={tone}>
        {value}
      </p>
      <p className="gs-metric-hint">{hint}</p>
    </div>
  )
}

function SeverityLedger({ totals }) {
  const total = SEVERITIES.reduce((sum, severity) => sum + (totals[severity] || 0), 0)
  return (
    <>
      <div className="gs-split-bar" role="img" aria-label="Findings by severity">
        {SEVERITIES.map((severity) =>
          totals[severity] > 0 ? (
            <span
              key={severity}
              data-sev={severity}
              style={{ width: `${(totals[severity] / Math.max(1, total)) * 100}%` }}
            />
          ) : null,
        )}
      </div>

      <div className="gs-legend-rows">
        {SEVERITIES.map((severity) => {
          const count = totals[severity] || 0
          return (
            <div className="gs-legend-row" key={severity}>
              <span className="gs-dot" data-sev={severity} style={{ background: SEV_COLOR[severity] }} />
              <span className="gs-legend-name">{severity}</span>
              <span
                className="gs-legend-track"
                aria-hidden="true"
                style={{
                  width: `${total ? Math.max(0, (count / total) * 100) : 0}%`,
                  background: SEV_COLOR[severity],
                }}
              />
              <span className="gs-legend-count">{count}</span>
              <span className="gs-legend-pct">
                {total ? Math.round((count / total) * 100) : 0}%
              </span>
            </div>
          )
        })}
      </div>

      <div className="gs-ledger-foot">
        <span>All stored reports combined</span>
        <span className="gs-ledger-total">{total}</span>
      </div>
    </>
  )
}

function StatusRow({ label, value, tone }) {
  return (
    <div className="gs-status-row">
      <span className="gs-status-label">{label}</span>
      <span className="gs-status-value" data-tone={tone}>
        {value}
      </span>
    </div>
  )
}

function SpecRow({ label, value, mono }) {
  return (
    <div className="gs-spec-row">
      <span className="gs-spec-label">{label}</span>
      <span className={mono ? 'gs-spec-value gs-mono' : 'gs-spec-value'}>{value}</span>
    </div>
  )
}

function formatStamp(value) {
  if (!value) return '—'
  const date = new Date(value)
  return `${date.toLocaleDateString()} ${date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  })}`
}

function formatDay(value) {
  if (!value) return '—'
  return new Date(value).toLocaleDateString()
}

function formatShortDay(value) {
  if (!value) return '—'
  return new Date(value).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function formatClock(value) {
  if (!value) return '—'
  return new Date(value).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}
