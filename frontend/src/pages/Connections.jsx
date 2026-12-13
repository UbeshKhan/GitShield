import { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle2,
  Cpu,
  Database,
  Globe,
  KeyRound,
  RefreshCw,
  Server,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { api, API_BASE_URL } from '../services/api.js'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'

/**
 * Connections.
 *
 * Infrastructure and integration diagnostics. All credentials remain on the
 * backend; this page only displays status and connectivity information.
 */
export default function Connections() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [health, setHealth] = useState(null)
  const [meta, setMeta] = useState(null)
  const [checkedAt, setCheckedAt] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [healthResult, metaResult] = await Promise.all([api.health(), api.meta()])
      setHealth(healthResult)
      setMeta(metaResult)
      setCheckedAt(new Date())
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  if (loading) return <LoadingState label="Loading connections…" />
  if (error)
    return (
      <ErrorState
        label="Could not reach the backend"
        message="Connections come from the running backend. Start it, then retry."
        onRetry={load}
      />
    )

  const healthy = health?.status === 'ok'

  return (
    <>
      <PageHeader
        eyebrow="Workspace"
        title="Connections"
        description="Backend and integration status. Configuration happens on the server, not in this browser."
        actions={
          <button type="button" className="gs-btn gs-btn--ghost" onClick={load}>
            <RefreshCw size={12} /> Refresh
          </button>
        }
      />

      <div className="gs-health">
        <span className="gs-badge" data-tone={healthy ? 'good' : 'bad'}>
          {healthy ? <CheckCircle2 size={10} /> : <XCircle size={10} />}
          {healthy ? 'Backend healthy' : `Backend ${health?.status || 'unreachable'}`}
        </span>
        <span className="gs-badge" data-tone={health?.database_ok ? 'good' : 'info'}>
          <Database size={10} />
            {' '}
            {health?.database_ok ? 'connected' : 'unavailable'}
        </span>
        <span className="gs-badge" data-tone="info">
          <ShieldCheck size={10} />
          {' '}
          read-only
        </span>
        <span className="gs-health-spacer" />
        <span className="gs-note">
          checked {checkedAt ? checkedAt.toLocaleTimeString() : '—'}
        </span>
      </div>

      <div className="gs-grid gs-grid--2">
        <Panel title="Backend connection" icon={Server}>
          <div className="gs-spec">
            <SpecRow label="API base URL" value={API_BASE_URL} mono />
            <SpecRow
              label="Status"
              value={health?.status === 'ok' ? 'healthy' : `degraded (${health?.status})`}
              ok={healthy}
            />
            <SpecRow label="App version" value={health?.version || '—'} mono />
            <SpecRow label="Environment" value={health?.env || meta?.app_env || '—'} mono />
          </div>
        </Panel>

        <Panel title="Database connectivity" icon={Database}>
          <div className="gs-spec">
            <SpecRow label="Status" value={health?.database_ok ? 'connected' : 'unavailable'} ok={health?.database_ok} />
            <SpecRow label="Database path" value={health?.database_path || '—'} mono />
          </div>
        </Panel>

        <Panel title="GitHub integration" icon={KeyRound}>
          <div className="gs-spec">
            <SpecRow
              label="GitHub token"
              value={
                meta?.github_token_configured
                  ? 'configured — private repositories allowed'
                  : 'not set — public repositories only'
              }
              ok={meta?.github_token_configured ? true : null}
            />
            <div className="gs-spec-row gs-spec-row--stack">
              <span className="gs-spec-label">Repository access mode</span>
              {meta?.github_token_configured
                ? <span className="gs-chip">private repositories</span>
                : <span className="gs-chip">public repositories only</span>}
            </div>
            <p className="gs-note">
              The token lives in the backend environment as <code>GITSHIELD_GITHUB_TOKEN</code>.
            </p>
          </div>
        </Panel>

        <Panel title="Source extensions" icon={Cpu}>
          <div className="gs-spec">
            <SpecRow label="Supported extensions" value={
              Array.isArray(meta?.supported_source_extensions) && meta.supported_source_extensions.length > 0
                ? meta.supported_source_extensions.map((e) => `<span className="gs-chip" key=${e}>${e}</span>`).join(' ')
                : '—'
            } mono />
          </div>
          <p className="gs-note">
            Source extensions are configured on the backend.
          </p>
        </Panel>

        <Panel title="This browser" icon={ShieldCheck}>
          <ul className="gs-list">
            <li className="gs-list-item">
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>No API keys or GitHub tokens are stored in the browser.</span>
            </li>
            <li className="gs-list-item">
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>Repository access is read-only. GitShield never pushes to a repository.</span>
            </li>
            <li className="gs-list-item">
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>Reports are read from the backend on demand. Nothing is cached locally.</span>
            </li>
          </ul>
          <p className="gs-note">
            The LogGuard write key is the one value this browser can hold. Set it on the Log Security
            page; it stays in this browser only.
          </p>
        </Panel>
      </div>

      {!healthy && (
        <div className="gs-alert" data-tone="bad" role="alert">
          <XCircle size={13} aria-hidden="true" />
          <div>
            <span className="gs-alert-title">The backend is not healthy</span>
            <p>Start the GitShield backend, then refresh this page.</p>
          </div>
        </div>
      )}
    </>
  )
}

function SpecRow({ label, value, mono, ok = null }) {
  return (
    <div className="gs-spec-row">
      <span className="gs-spec-label">{label}</span>
      <span
        className={mono ? 'gs-spec-value gs-mono' : 'gs-spec-value'}
        style={ok === false ? { color: 'var(--gs-danger)' } : undefined}
      >
        {ok === true && <CheckCircle2 size={11} style={{ color: 'var(--gs-accent)' }} />}
        {ok === false && <XCircle size={11} style={{ color: 'var(--gs-danger)' }} />}
        {value}
      </span>
    </div>
  )
}