import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, FileText, Info, Plus } from 'lucide-react'
import { api } from '../services/api.js'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import EmptyState from '../components/EmptyState.jsx'
import SeverityBadge from '../components/SeverityBadge.jsx'

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']

/**
 * Report archive.
 *
 * Lists every stored report from GET /reports in one dense ledger. Opening a
 * row reads that report from GET /reports/{id} and shows its summary, severity
 * breakdown and recommendations inline. There is no export endpoint in the
 * API, so no download button is shown.
 */
export default function Reports() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [reports, setReports] = useState([])
  const [openId, setOpenId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setReports((await api.listReports()) || [])
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function toggleDetails(id) {
    if (openId === id) {
      setOpenId(null)
      setDetail(null)
      return
    }
    setOpenId(id)
    setDetail(null)
    setDetailError(null)
    setDetailLoading(true)
    try {
      setDetail(await api.getReport(id))
    } catch (err) {
      setDetailError(err.message)
    } finally {
      setDetailLoading(false)
    }
  }

  const totals = useMemo(
    () => reports.reduce((sum, report) => sum + (report.total_findings || 0), 0),
    [reports],
  )

  if (loading) return <LoadingState label="Loading reports…" />

  if (error) return <ErrorState label="Could not load reports" message={error.message} onRetry={load} />

  return (
    <>
      <PageHeader
        eyebrow="Repository analysis"
        title="Reports"
        description={
          reports.length === 0
            ? 'Every analysis stores one report. Run a scan to create the first one.'
            : 'Every stored analysis, newest first. Open a row to read its summary, severity breakdown and recommendations.'
        }
        actions={
          <Link to="/analysis/new" className="gs-btn gs-btn--primary">
            <Plus size={13} /> Analyze a repository
          </Link>
        }
      />

      {reports.length === 0 ? (
        <Panel>
          <EmptyState
            icon={FileText}
            title="No reports yet"
            message="A report is written when an analysis finishes. Start one with a public GitHub repository."
            action={
              <Link to="/analysis/new" className="gs-btn gs-btn--primary gs-btn--sm">
                <Plus size={12} /> Analyze a repository
              </Link>
            }
          />
        </Panel>
      ) : (
        <>
          <div className="gs-metrics">
            <div>
              <div className="gs-metric-top">
                <span className="gs-metric-label">Reports stored</span>
              </div>
              <p className="gs-metric-value">{reports.length}</p>
              <p className="gs-metric-hint">one per finished analysis</p>
            </div>
            <div>
              <div className="gs-metric-top">
                <span className="gs-metric-label">Findings</span>
              </div>
              <p className="gs-metric-value">{totals}</p>
              <p className="gs-metric-hint">summed across the archive</p>
            </div>
            <div>
              <div className="gs-metric-top">
                <span className="gs-metric-label">Latest</span>
              </div>
              <p className="gs-metric-value" style={{ fontSize: '1.05rem', lineHeight: 1.5 }}>
                {reports[0].repository}
              </p>
              <p className="gs-metric-hint">{new Date(reports[0].generated_at).toLocaleString()}</p>
            </div>
            <div>
              <div className="gs-metric-top">
                <span className="gs-metric-label">Provider</span>
              </div>
              <p className="gs-metric-value" style={{ fontSize: '1.05rem', lineHeight: 1.5 }}>
                {reports[0].ai_provider || '—'}
              </p>
              <p className="gs-metric-hint">reported by the newest scan</p>
            </div>
          </div>

          <Panel title="Report archive" icon={FileText} flush>
            <div className="gs-table-scroll">
              <table className="gs-table">
                <thead>
                  <tr>
                    <th>Repository</th>
                    <th>Branch</th>
                    <th>Generated</th>
                    <th className="gs-cell-num">Findings</th>
                    <th>Top severity</th>
                    <th aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {reports.map((report) => {
                    const open = openId === report.id
                    return (
                      <Fragment key={report.id}>
                        <tr className="gs-report-row">
                          <td>
                            <Link to={`/findings?reportId=${report.id}`} className="gs-report-name">
                              {report.repository}
                            </Link>
                            <span className="gs-report-sub">
                              {report.ai_provider || 'provider —'}
                              {report.commit_sha ? ` · ${report.commit_sha.slice(0, 7)}` : ''}
                            </span>
                          </td>
                          <td className="gs-mono">{report.branch || '—'}</td>
                          <td className="gs-mono">
                            {new Date(report.generated_at).toLocaleString()}
                          </td>
                          <td className="gs-cell-num">{report.total_findings}</td>
                          <td>
                            <SeverityBadge severity={report.top_severity} />
                          </td>
                          <td className="gs-cell-num">
                            <div className="gs-report-actions">
                              <Link
                                to={`/findings?reportId=${report.id}`}
                                className="gs-btn gs-btn--ghost gs-btn--sm"
                              >
                                Open <ArrowRight size={11} />
                              </Link>
                              <button
                                type="button"
                                onClick={() => toggleDetails(report.id)}
                                className="gs-btn gs-btn--quiet gs-btn--sm"
                                aria-expanded={open}
                              >
                                {open ? 'Hide' : 'Details'}
                              </button>
                            </div>
                          </td>
                        </tr>

                        {open && (
                          <tr className="gs-report-detail">
                            <td colSpan={6}>
                              <div className="gs-report-detail-inner">
                                {detailLoading ? (
                                  <p className="gs-note">Loading details…</p>
                                ) : detailError ? (
                                  <p className="gs-alert" data-tone="bad">
                                    {detailError}
                                  </p>
                                ) : detail ? (
                                  <>
                                    {detail.summary_text && (
                                      <p className="gs-sub" style={{ color: 'var(--gs-muted)' }}>
                                        {detail.summary_text}
                                      </p>
                                    )}

                                    {detail.summary?.by_severity && (
                                      <div className="gs-legend">
                                        {SEVERITIES.map((severity) => {
                                          const count = detail.summary.by_severity[severity] || 0
                                          return count > 0 ? (
                                            <span className="gs-legend-item" key={severity}>
                                              <SeverityBadge severity={severity} />
                                              <span style={{ color: 'var(--gs-text)' }}>{count}</span>
                                            </span>
                                          ) : null
                                        })}
                                      </div>
                                    )}

                                    {detail.recommendations?.length > 0 && (
                                      <div>
                                        <p className="gs-kv-label" style={{ marginBottom: 8 }}>
                                          Recommendations
                                        </p>
                                        <ul className="gs-list">
                                          {detail.recommendations.map((recommendation, index) => (
                                            <li
                                              className="gs-list-item"
                                              key={`${recommendation}-${index}`}
                                            >
                                              <Info size={12} aria-hidden="true" />
                                              <span>{recommendation}</span>
                                            </li>
                                          ))}
                                        </ul>
                                      </div>
                                    )}
                                  </>
                                ) : null}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </>
  )
}
