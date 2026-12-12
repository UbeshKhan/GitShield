import { useEffect, useState } from 'react'
import {
  Server,
  Cpu,
  KeyRound,
  Database,
  ShieldCheck,
  CheckCircle2,
  XCircle,
  Loader2,
} from 'lucide-react'
import { api, API_BASE_URL } from '../services/api.js'
import LoadingState from '../components/LoadingState.jsx'
import ErrorState from '../components/ErrorState.jsx'

/**
 * The Settings page.
 *
 * This is *informational only*. The GitShield backend owns every credential
 * (GitHub token, LLM API keys) — none of them ever reach the browser. So this
 * page just reports what the backend told us, and points the user to the
 * backend `.env` for actual configuration. There are no key inputs here on
 * purpose.
 */
export default function Settings() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [health, setHealth] = useState(null)
  const [meta, setMeta] = useState(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const [h, m] = await Promise.all([api.health(), api.meta()])
      setHealth(h)
      setMeta(m)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  if (loading) return <LoadingState label="Loading settings…" />
  if (error)
    return (
      <div className="mx-auto max-w-xl">
        <ErrorState
          label="Could not reach the backend"
          message="Settings come from the running backend. Start it first, then retry."
          onRetry={load}
        />
      </div>
    )

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-5">
      {/* Backend connection. */}
      <Section icon={Server} title="Backend connection">
        <Row label="API base URL" value={API_BASE_URL} mono />
        <Row
          label="Status"
          value={health.status === 'ok' ? 'healthy' : `degraded (${health.status})`}
          ok={health.status === 'ok'}
        />
        <Row label="App version" value={health.version || '—'} mono />
        <Row label="Environment" value={health.env || meta?.app_env || '—'} mono />
      </Section>

      {/* AI provider. */}
      <Section icon={Cpu} title="AI provider">
        <Row label="Provider" value={meta?.ai_provider || health?.ai_provider || '—'} />
        <Row label="Model" value={meta?.ai_model || '—'} mono />
        <InfoNote>
          The AI provider is configured on the <strong>backend</strong>, not here. Set it with
          environment variables: <code>AI_PROVIDER</code> (one of <code>mock</code>,{' '}
          <code>gemini</code>, <code>groq</code>, <code>adaption</code>) plus the matching
          API key (<code>GEMINI_API_KEY</code> / <code>GROQ_API_KEY</code> /{' '}
          <code>ADAPTION_API_KEY</code>). See the root{' '}
          <code>.env.example</code>. No keys are shown or editable from this page.
        </InfoNote>
      </Section>

      {/* GitHub integration. */}
      <Section icon={KeyRound} title="GitHub integration">
        <Row
          label="GitHub token"
          value={meta?.github_token_configured ? 'configured (public analysis works without one)' : 'not required for public repos'}
          ok={meta?.github_token_configured !== false}
        />
        <InfoNote>
          A personal access token is optional and lives only in the backend environment
          (<code>GITHUB_TOKEN</code>). It is never sent to or stored in the browser.
        </InfoNote>
      </Section>

      {/* Data store. */}
      <Section icon={Database} title="Data store">
        <Row
          label="Database"
          value={health?.database_ok ? 'connected' : 'unavailable'}
          ok={health?.database_ok}
        />
      </Section>

      {/* Security posture. */}
      <Section icon={ShieldCheck} title="This dashboard">
        <InfoNote>
          GitShield keeps all secrets server-side. This frontend only ever receives public
          status flags — it never stores GitHub tokens or LLM keys, in the UI, local storage,
          or environment variables.
        </InfoNote>
      </Section>

      <div className="flex items-center justify-between pt-1">
        <button onClick={load} className="btn-ghost">
          <Loader2 className="h-4 w-4" /> Refresh
        </button>
        <p className="text-xs text-slate-600">
          {health?.status === 'ok' ? <CheckCircle2 className="inline h-4 w-4 text-accent" /> : <XCircle className="inline h-4 w-4 text-red-400" />}
          &nbsp;{new Date().toLocaleTimeString()}
        </p>
      </div>
    </div>
  )
}

function Section({ icon: Icon, title, children }) {
  return (
    <section className="card p-5">
      <div className="mb-4 flex items-center gap-2.5">
        <div className="grid h-9 w-9 place-items-center rounded-lg bg-ink-800 text-accent">
          <Icon className="h-5 w-5" />
        </div>
        <h2 className="text-base font-semibold text-slate-100">{title}</h2>
      </div>
      <div className="flex flex-col gap-3">{children}</div>
    </section>
  )
}

function Row({ label, value, mono, ok = null }) {
  return (
    <div className="flex items-center justify-between gap-4 text-sm">
      <span className="text-slate-500">{label}</span>
      <span className={`flex items-center gap-1.5 text-right ${mono ? 'font-mono text-xs' : ''} ${ok === false ? 'text-slate-400' : ok ? 'text-accent' : 'text-slate-200'}`}>
        {ok === false ? <XCircle className="h-3.5 w-3.5 text-slate-500" /> : ok ? <CheckCircle2 className="h-3.5 w-3.5" /> : null}
        {value}
      </span>
    </div>
  )
}

function InfoNote({ children }) {
  return (
    <div className="rounded-md border border-ink-700 bg-ink-900 p-3 text-xs leading-relaxed text-slate-400">
      {children}
    </div>
  )
}
