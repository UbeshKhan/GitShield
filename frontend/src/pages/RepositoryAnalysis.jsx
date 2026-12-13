import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, GitBranch, Lock, TriangleAlert } from 'lucide-react'
import { api } from '../services/api.js'
import PageHeader from '../components/PageHeader.jsx'
import Panel from '../components/Panel.jsx'
import RepositoryInput from '../components/RepositoryInput.jsx'

const STEPS = [
  { title: 'Fetch', text: 'The default branch is resolved and the file tree is read.' },
  { title: 'Scan', text: 'Security, bug, quality and dependency detectors run.' },
  { title: 'Verify', text: 'Duplicates are merged and each finding is checked against its code.' },
  { title: 'Report', text: 'The report is stored as JSON and rendered as Markdown.' },
]

/**
 * "Analyze Repository": starts a run with POST /analysis/start.
 *
 * The backend answers 202 with a run id, and the page moves to the live
 * progress view for that id. Backend error messages are shown as they arrive.
 */
export default function RepositoryAnalysis() {
  const navigate = useNavigate()
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)

  async function handleSubmit(payload) {
    setSubmitting(true)
    setError(null)
    try {
      const run = await api.startAnalysis({
        owner: payload.owner,
        name: payload.name,
        branch: payload.branch || undefined,
        wait: false,
      })
      navigate(`/analysis/${run.id}`)
    } catch (err) {
      setError(err)
      setSubmitting(false)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="Repository analysis"
        title="Start a repository analysis."
        description="Paste a public GitHub repository. GitShield reads the source, runs the scanners and writes one de-duplicated report. Repositories are never modified."
      />

      <div className="gs-grid gs-grid--main">
        <Panel title="Target repository" icon={GitBranch}>
          <RepositoryInput onSubmit={handleSubmit} submitting={submitting} />

          {error && (
            <div className="gs-alert" data-tone="bad" role="alert" style={{ marginTop: 16 }}>
              <TriangleAlert size={13} aria-hidden="true" />
              <div>
                <span className="gs-alert-title">Could not start the analysis</span>
                <p>{error.message}</p>
                {error.status && <p className="gs-note">HTTP {error.status}</p>}
              </div>
            </div>
          )}

          <div className="gs-detectors">
            <span className="gs-aside-label">Detectors the planner enables</span>
            <div className="gs-spec">
              <div className="gs-spec-row">
                <span className="gs-spec-label">Security</span>
                <span className="gs-spec-value">credentials · unsafe calls</span>
              </div>
              <div className="gs-spec-row">
                <span className="gs-spec-label">Bugs</span>
                <span className="gs-spec-value">logic · error handling</span>
              </div>
              <div className="gs-spec-row">
                <span className="gs-spec-label">Quality</span>
                <span className="gs-spec-value">duplication · maintainability</span>
              </div>
              <div className="gs-spec-row">
                <span className="gs-spec-label">Dependencies</span>
                <span className="gs-spec-value">manifests · loose ranges</span>
              </div>
            </div>
            <p className="gs-note">
              Scanners run first. Optional AI review adds context around what a scanner flags.
            </p>
          </div>
        </Panel>

        <div className="gs-stack">
          <div className="gs-aside">
            <span className="gs-aside-label">Analysis pipeline</span>
            <ol className="gs-steps">
              {STEPS.map((step, index) => (
                <li className="gs-step" key={step.title} data-first={index === 0 ? 'true' : 'false'}>
                  <span className="gs-step-index" aria-hidden="true" />
                  <span>
                    <span className="gs-step-title">
                      {String(index + 1).padStart(2, '0')} · {step.title}
                    </span>
                    <span className="gs-step-text">{step.text}</span>
                  </span>
                </li>
              ))}
            </ol>
            <p className="gs-note">
              The run continues on the backend. The progress page polls it and shows the state the
              backend reports, with no estimated percentage.
            </p>
          </div>

          <div className="gs-aside">
            <span className="gs-aside-label">Access</span>
            <div className="gs-spec">
              <div className="gs-spec-row">
                <span className="gs-spec-label">Repository access</span>
                <span className="gs-spec-value">read-only</span>
              </div>
              <div className="gs-spec-row">
                <span className="gs-spec-label">Credentials</span>
                <span className="gs-spec-value">server-side only</span>
              </div>
              <div className="gs-spec-row">
                <span className="gs-spec-label">Report format</span>
                <span className="gs-spec-value">JSON · Markdown</span>
              </div>
            </div>
            <p className="gs-note" style={{ display: 'flex', gap: 6 }}>
              <Lock size={10} aria-hidden="true" style={{ flex: 'none', marginTop: 3 }} />
              The GitHub token and AI keys stay on the backend. The browser never receives them.
            </p>
            <a href="/reports" className="gs-btn gs-btn--ghost gs-btn--sm">
              Read previous reports <ArrowRight size={11} />
            </a>
          </div>
        </div>
      </div>
    </>
  )
}
