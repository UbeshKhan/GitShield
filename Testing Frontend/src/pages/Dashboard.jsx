import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, FileText, Bug, AlertTriangle, Plus, Search } from 'lucide-react'
import { api, API_BASE_URL } from '../services/api.js'
import StatCard from '../components/StatCard.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'
import SeverityBadge from '../components/SeverityBadge.jsx'

const SEVERITY_ORDER = ['critical', 'high', 'medium', 'low', 'info']

export default function Dashboard() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [health, setHealth] = useState(null)
  const [meta, setMeta] = useState(null)
  const [reports, setReports] = useState([])
  const [criticals, setCriticals] = useState(null) // null until computed

  async function load() {
    setLoading(true)
    setError(null)
    try {
      // health + meta + report list all live behind the same backend.
      const [h, m, list] = await Promise.all([api.health(), api.meta(), api.listReports()])
      setHealth(h)
      setMeta(m)
      setReports(list || [])
      // Critical count needs the full report (its summary breakdown).
      try {
        const full = await Promise.all((list || []).map((r) => api.getReport(r.id)))
        let c = 0
        full.forEach((rep) => {
          c += rep?.summary?.by_severity?.critical || 0
        })
        setCriticals(c)
      } catch {
        setCriticals(null) // not fatal — show "n/a" rather than the whole dashboard
      }
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  if (loading) return <LoadingState label="Loading dashboard…" />
  if (error)
    return (
      <ErrorState
        label="Could not load the dashboard"
        message={error.message}
        onRetry={load}
      />
    )

  const totalFindings = reports.reduce((sum, r) => sum + (r.total_findings || 0), 0)
  const backendUp = health && health.status === 'ok'
  const recent = reports.slice(0, 5)

  return (
    <div className="flex flex-col gap-6">
      {/* Quick action. */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-100">Security &amp; code analysis</h2>
          <p className="text-sm text-slate-500">
            Analyze a GitHub repository for bugs, vulnerabilities and quality issues.
          </p>
        </div>
        <Link to="/analysis/new" className="btn-primary">
          <Plus className="h-4 w-4" /> Analyze a repository
        </Link>
      </div>

      {/* Stat cards. */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          icon={Activity}
          label="Backend status"
          value={backendUp ? 'Online' : 'Offline'}
          tone={backendUp ? 'good' : 'bad'}
          hint={backendUp ? meta?.ai_provider : API_BASE_URL}
        />
        <StatCard
          icon={FileText}
          label="Analyses completed"
          value={reports.length}
          hint={`${reports.length} report${reports.length === 1 ? '' : 's'}`}
        />
        <StatCard
          icon={Bug}
          label="Total findings"
          value={totalFindings}
          hint="across all reports"
        />
        <StatCard
          icon={AlertTriangle}
          label="Critical vulnerabilities"
          value={criticals ?? 'n/a'}
          tone={criticals ? (criticals > 0 ? 'bad' : 'good') : 'default'}
          hint={criticals === null ? 'unavailable' : 'severity: critical'}
        />
      </div>

      {/* Recent history. */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
            Recent analyses
          </h3>
          <Link to="/reports" className="text-sm text-accent hover:underline">
            View all
          </Link>
        </div>

        {recent.length === 0 ? (
          <div className="card flex flex-col items-center gap-3 p-8 text-center text-slate-500">
            <Search className="h-6 w-6" />
            <p className="text-sm">No analyses yet. Start one to see results here.</p>
            <Link to="/analysis/new" className="btn-primary">
              <Plus className="h-4 w-4" /> Analyze a repository
            </Link>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-ink-800">
            <table className="min-w-full text-sm">
              <thead>
                <tr className="border-b border-ink-800 bg-ink-900 text-left text-xs uppercase tracking-wider text-slate-500">
                  <th className="px-4 py-3 font-medium">Repository</th>
                  <th className="px-4 py-3 font-medium">Branch</th>
                  <th className="px-4 py-3 font-medium">Date</th>
                  <th className="px-4 py-3 font-medium">Provider</th>
                  <th className="px-4 py-3 font-medium">Findings</th>
                  <th className="px-4 py-3 font-medium">Top severity</th>
                  <th className="px-4 py-3 font-medium"></th>
                </tr>
              </thead>
              <tbody>
                {recent.map((r) => (
                  <tr
                    key={r.id}
                    className="border-b border-ink-800/60 last:border-0 hover:bg-ink-900/50"
                  >
                    <td className="px-4 py-3">
                      <Link to={`/findings?reportId=${r.id}`} className="font-medium text-slate-100 hover:text-accent">
                        {r.repository}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-slate-400">{r.branch || '—'}</td>
                    <td className="px-4 py-3 text-slate-400">
                      {new Date(r.generated_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-slate-400">{r.ai_provider}</td>
                    <td className="px-4 py-3 text-slate-400">{r.total_findings}</td>
                    <td className="px-4 py-3">
                      <SeverityBadge severity={r.top_severity} />
                    </td>
                    <td className="px-4 py-3">
                      <Link to={`/findings?reportId=${r.id}`} className="text-xs text-accent hover:underline">
                        View
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Severity legend for context. */}
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <span>Severities:</span>
        {SEVERITY_ORDER.map((s) => (
          <SeverityBadge key={s} severity={s} />
        ))}
      </div>
    </div>
  )
}
