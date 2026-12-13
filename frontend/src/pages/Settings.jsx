import { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle2,
  Cpu,
  Database,
  RefreshCw,
  Save,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { api } from '../services/api.js'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'

/**
 * Settings.
 *
 * AI provider selection. All credentials are managed on the backend via
 * environment variables — this page never displays or accepts secrets.
 */
export default function Settings() {
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)
  const [health, setHealth] = useState(null)
  const [meta, setMeta] = useState(null)
  const [userSettings, setUserSettings] = useState(null)
  const [provider, setProvider] = useState('gemini')
  const [checkedAt, setCheckedAt] = useState(null)
  const [saveResult, setSaveResult] = useState(null)

  let credentialStatus = null
  let credentialOk = null

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [healthResult, metaResult, settingsResult] = await Promise.all([
        api.health(),
        api.meta(),
        api.getSettings(),
      ])
      setHealth(healthResult)
      setMeta(metaResult)
      setUserSettings(settingsResult)
      setProvider(settingsResult?.ai_provider || 'gemini')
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

  const handleSave = useCallback(async () => {
    setSaving(true)
    setSaveResult(null)
    try {
      const result = await api.updateSettings({ ai_provider: provider })
      setSaveResult({ ok: true, effective: result.effective_provider })
      await load()
    } catch (err) {
      setSaveResult({ ok: false, message: err.message })
    } finally {
      setSaving(false)
    }
  }, [provider, load])

  if (loading) return <LoadingState label="Loading settings…" />
  if (error)
    return (
      <ErrorState
        label="Could not reach the backend"
        message="Settings come from the running backend. Start it, then retry."
        onRetry={load}
      />
    )

  const healthy = health?.status === 'ok'

  // Compute credential status for the selected provider
  if (provider === 'gemini') {
    credentialStatus = meta?.gemini_configured
    credentialOk = meta?.gemini_configured
  } else if (provider === 'groq') {
    credentialStatus = meta?.groq_configured
    credentialOk = meta?.groq_configured
  } else {
    credentialStatus = meta?.adaption_configured
    credentialOk = meta?.adaption_configured
  }
  const envVarMap = { gemini: 'GEMINI', groq: 'GROQ', adaption: 'ADAPTION' }
  const envVarName = envVarMap[provider]

  return (
    <>
      <PageHeader
        eyebrow="Workspace"
        title="Settings"
        description="Select the AI provider used for code analysis and report generation."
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

      <Panel title="AI Provider" icon={Cpu}>
        <div className="gs-spec">
          <SpecRow label="Active provider" value={userSettings?.ai_provider || provider} />
          <SpecRow label="Model" value={userSettings?.ai_model || meta?.ai_model || '—'} mono />
          <div className="gs-spec-row">
            <span className="gs-spec-label">Select provider</span>
            <select
              className="gs-select"
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
            >
              <option value="gemini">Gemini</option>
              <option value="groq">Groq</option>
              <option value="adaption">Adaption</option>
            </select>
          </div>

          <SpecRow
            label="Credential status"
            value={credentialStatus}
            ok={credentialOk}
          />
          {provider != 'gemini' && provider != 'groq' && provider != 'adaption' && true && (
            <p className="gs-note" style={{ marginTop: 4 }}>
              The {provider} API key is not set on the backend. Set it via the
              <code>GITSHIELD_{envVarName}_API_KEY</code>
              environment variable, then restart the backend.
            </p>
          )}
          {provider === 'adaption' && (
            <p className="gs-note" style={{ marginTop: 4 }}>
              GitShield uses our existing Adaption model integration. The
              credential is read from the backend environment and never exposed
              in the browser.
            </p>
          )}
          {provider === 'adaption' && meta?.adaption_configured === false && (
            <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 4 }}>
              Adaption is selected, but the backend has no API key. Scans will
              fail with a provider error until you set
              <code> GITSHIELD_ADAPTION_API_KEY</code> and restart the backend.
            </p>
          )}
        </div>
        <button
          type="button"
          className="gs-btn"
          onClick={handleSave}
          disabled={saving}
        >
          <Save size={13} />
          {saving ? 'Saving…' : 'Save provider selection'}
        </button>
        {saveResult?.ok && (
          <p className="gs-note" style={{ color: 'var(--gs-accent)', marginTop: 8 }}>
            Saved. Effective provider: {saveResult.effective}
            {saveResult.effective === 'mock' && ' (no key configured, falling back to mock)'}
            {saveResult.effective === 'adaption' && !meta?.adaption_configured &&
              ' (Adaption has no API key, so scans will fail with a provider error)'}
          </p>
        )}
        {saveResult && !saveResult.ok && (
          <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 8 }}>
            {saveResult.message}
          </p>
        )}
      </Panel>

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