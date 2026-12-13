import { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle2,
  Cpu,
  Database,
  Eye,
  EyeOff,
  KeyRound,
  RefreshCw,
  Save,
  ShieldCheck,
  Trash2,
  XCircle,
  Zap,
} from 'lucide-react'
import { api } from '../services/api.js'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'

const PROVIDERS = ['adaption', 'gemini', 'groq']
const PROVIDER_LABELS = {
  adaption: 'Adaption',
  gemini: 'Gemini',
  groq: 'Groq',
}
const DEFAULT_PROVIDER = 'adaption'

/**
 * Settings.
 *
 * Adaption is the product default and uses the backend's project key.
 * Gemini and Groq use a per-user key that is sent to an authenticated backend
 * endpoint, encrypted at rest, and never stored in browser storage.
 */
export default function Settings() {
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState(null)
  const [health, setHealth] = useState(null)
  const [userSettings, setUserSettings] = useState(null)
  const [provider, setProvider] = useState(DEFAULT_PROVIDER)
  const [apiKey, setApiKey] = useState('')
  const [showKey, setShowKey] = useState(false)
  const [checkedAt, setCheckedAt] = useState(null)
  const [saveResult, setSaveResult] = useState(null)
  const [testResult, setTestResult] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [healthResult, settingsResult] = await Promise.all([
        api.health(),
        api.getSettings(),
      ])
      setHealth(healthResult)
      setUserSettings(settingsResult)
      const serverProvider = settingsResult?.ai_provider
      setProvider(PROVIDERS.includes(serverProvider) ? serverProvider : DEFAULT_PROVIDER)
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

  const isUserKeyProvider = provider === 'gemini' || provider === 'groq'
  const label = PROVIDER_LABELS[provider] || provider

  const credentialConfigured =
    provider === 'gemini'
      ? userSettings?.gemini_configured
      : provider === 'groq'
        ? userSettings?.groq_configured
        : userSettings?.adaption_configured

  const credentialText =
    provider === 'adaption'
      ? credentialConfigured
        ? 'Managed by GitShield'
        : 'Not configured on backend'
      : credentialConfigured
        ? 'Configured'
        : 'Not configured'

  const handleProviderChange = useCallback((value) => {
    setProvider(value)
    setApiKey('')
    setShowKey(false)
    setSaveResult(null)
    setTestResult(null)
  }, [])

  const handleSave = useCallback(async () => {
    setSaving(true)
    setSaveResult(null)
    setTestResult(null)
    try {
      const trimmedKey = apiKey.trim()
      if (isUserKeyProvider && trimmedKey) {
        await api.saveCredential({ provider, api_key: trimmedKey })
      }
      const result = await api.updateSettings({ ai_provider: provider })
      setSaveResult({ ok: true, effective: result.effective_provider })
      setApiKey('')
      setShowKey(false)
      await load()
    } catch (err) {
      setSaveResult({ ok: false, message: err.message })
    } finally {
      setSaving(false)
    }
  }, [apiKey, isUserKeyProvider, provider, load])

  const handleTest = useCallback(async () => {
    setTesting(true)
    setTestResult(null)
    try {
      const body = { ai_provider: provider }
      if (isUserKeyProvider && apiKey.trim()) {
        // Draft key is used for this request only; it is not persisted here.
        body.api_key = apiKey.trim()
      }
      const result = await api.testProvider(body)
      setTestResult(result)
    } catch (err) {
      setTestResult({ ok: false, message: err.message })
    } finally {
      setTesting(false)
    }
  }, [apiKey, isUserKeyProvider, provider])

  const handleRemove = useCallback(async () => {
    setDeleting(true)
    setSaveResult(null)
    setTestResult(null)
    try {
      const result = await api.deleteCredential(provider)
      setSaveResult({
        ok: true,
        effective: result.effective_provider,
        message: `${label} key removed.`,
      })
      setApiKey('')
      setShowKey(false)
      await load()
    } catch (err) {
      setSaveResult({ ok: false, message: err.message })
    } finally {
      setDeleting(false)
    }
  }, [label, provider, load])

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
  const serverProvider = userSettings?.ai_provider
  const environmentOverride = serverProvider && !PROVIDERS.includes(serverProvider)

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
          <SpecRow label="Active provider" value={serverProvider || provider} />
          <SpecRow label="Model" value={userSettings?.ai_model || '—'} mono />
          <div className="gs-spec-row">
            <span className="gs-spec-label">Select provider</span>
            <select
              className="gs-select"
              value={provider}
              onChange={(e) => handleProviderChange(e.target.value)}
              aria-label="Select AI provider"
            >
              <option value="adaption">Adaption</option>
              <option value="gemini">Gemini</option>
              <option value="groq">Groq</option>
            </select>
          </div>

          <SpecRow
            label="Credential status"
            value={credentialText}
            ok={Boolean(credentialConfigured)}
          />

          {environmentOverride && (
            <p className="gs-note" style={{ marginTop: 4 }}>
              The backend environment is currently set to {serverProvider}. Choose
              a provider above and save to use it for your account.
            </p>
          )}

          {provider === 'adaption' && (
            <p className="gs-note" style={{ marginTop: 4 }}>
              Adaption is provided by GitShield. The project key is read from the
              backend environment and never sent to the browser.
            </p>
          )}
          {provider === 'adaption' && credentialConfigured === false && (
            <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 4 }}>
              The backend is missing the project&apos;s Adaption key. Scans will
              return a clear provider error until an operator configures it.
            </p>
          )}

          {isUserKeyProvider && (
            <div className="gs-field" style={{ marginTop: 12 }}>
              <label className="gs-label" htmlFor="provider-api-key">
                <KeyRound size={11} /> {label} API key
              </label>
              <div className="gs-key-field">
                <input
                  id="provider-api-key"
                  className="gs-input"
                  type={showKey ? 'text' : 'password'}
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={
                    credentialConfigured
                      ? `Enter a new ${label} key to replace the saved one`
                      : `Paste your ${label} API key`
                  }
                  autoComplete="off"
                  autoCapitalize="off"
                  spellCheck={false}
                />
                <button
                  type="button"
                  className="gs-key-toggle"
                  onClick={() => setShowKey((visible) => !visible)}
                  aria-label={showKey ? 'Hide API key' : 'Show API key'}
                  aria-pressed={showKey}
                >
                  {showKey ? <EyeOff size={14} /> : <Eye size={14} />}
                </button>
              </div>
              <p className="gs-help">
                Saved encrypted on the backend for your account only. Never kept
                in localStorage, sessionStorage, or the browser bundle.
              </p>
            </div>
          )}

          {isUserKeyProvider && credentialConfigured === false && !apiKey.trim() && (
            <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 4 }}>
              Add your {label} API key before running a scan. The backend will
              return a clear provider error until a key is saved.
            </p>
          )}
        </div>

        <div className="gs-settings-actions">
          <button
            type="button"
            className="gs-btn"
            onClick={handleSave}
            disabled={saving || testing || deleting}
          >
            <Save size={13} />
            {saving ? 'Saving…' : 'Save'}
          </button>
          <button
            type="button"
            className="gs-btn gs-btn--ghost"
            onClick={handleTest}
            disabled={testing || saving || deleting}
          >
            <Zap size={13} />
            {testing ? 'Testing…' : 'Test connection'}
          </button>
          {isUserKeyProvider && credentialConfigured && (
            <button
              type="button"
              className="gs-btn gs-btn--danger"
              onClick={handleRemove}
              disabled={deleting || saving || testing}
            >
              <Trash2 size={13} />
              {deleting ? 'Removing…' : 'Remove saved key'}
            </button>
          )}
        </div>

        {saveResult?.ok && (
          <p className="gs-note" style={{ color: 'var(--gs-accent)', marginTop: 8 }} role="status">
            {saveResult.message || `Saved. Effective provider: ${saveResult.effective}`}
          </p>
        )}
        {saveResult && !saveResult.ok && (
          <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 8 }} role="alert">
            {saveResult.message}
          </p>
        )}
        {testResult && (
          <p
            className="gs-note"
            role="status"
            style={{
              color: testResult.ok ? 'var(--gs-accent)' : 'var(--gs-danger)',
              marginTop: 8,
            }}
          >
            {testResult.message}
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
