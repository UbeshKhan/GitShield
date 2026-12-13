import { useState } from 'react'
import { AlertCircle, Check, GitBranch, Play } from 'lucide-react'
import { parseGitHubRepo, isSafeBranch } from '../lib/github.js'

/**
 * Repository input form used to start an analysis.
 *
 * The user pastes a GitHub URL (or `owner/repo`); we parse it live and show the
 * detected owner/name/branch. An optional branch field overrides the branch.
 * `onSubmit` fires with a validated `{ owner, name, branch }` payload. The
 * backend validates the same rules again.
 */
export default function RepositoryInput({ onSubmit, submitting }) {
  const [url, setUrl] = useState('')
  const [branch, setBranch] = useState('')

  const parsed = parseGitHubRepo(url)
  const branchValid = isSafeBranch(branch)
  const canSubmit = parsed.valid && branchValid && !submitting

  function handleSubmit(event) {
    event.preventDefault()
    if (!canSubmit) return
    const finalBranch = branch.trim() || parsed.branch || undefined
    onSubmit({ owner: parsed.owner, name: parsed.name, branch: finalBranch })
  }

  return (
    <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="gs-field">
        <label htmlFor="repo" className="gs-label">
          GitHub repository
        </label>
        <input
          id="repo"
          type="text"
          className="gs-input"
          placeholder="https://github.com/owner/repo  (or owner/repo)"
          value={url}
          onChange={(event) => {
            setUrl(event.target.value)
            const next = parseGitHubRepo(event.target.value)
            if (next.valid && next.branch) setBranch(next.branch)
          }}
          autoComplete="off"
          spellCheck="false"
        />
        {parsed.valid ? (
          <p className="gs-help" data-tone="good">
            <Check size={13} aria-hidden="true" />
            {parsed.owner}/{parsed.name}
            {parsed.branch && <> · branch {parsed.branch}</>}
          </p>
        ) : url ? (
          <p className="gs-help" data-tone="bad">
            <AlertCircle size={13} aria-hidden="true" />
            {parsed.error}
          </p>
        ) : (
          <p className="gs-help">Public repositories work without a token.</p>
        )}
      </div>

      <div className="gs-field">
        <label htmlFor="branch" className="gs-label">
          Branch <span style={{ color: 'var(--gs-dim)', letterSpacing: 0 }}>(optional)</span>
        </label>
        <div className="gs-inline-icon">
          <GitBranch size={14} aria-hidden="true" />
          <input
            id="branch"
            type="text"
            className="gs-input"
            placeholder={parsed.branch ? `defaults to ${parsed.branch}` : 'default branch'}
            value={branch}
            onChange={(event) => setBranch(event.target.value)}
            autoComplete="off"
            spellCheck="false"
          />
        </div>
        {branch !== '' && !branchValid && (
          <p className="gs-help" data-tone="bad">
            Branch names cannot start with “/” or contain “..”.
          </p>
        )}
      </div>

      <button type="submit" disabled={!canSubmit} className="gs-btn gs-btn--primary">
        <Play size={14} aria-hidden="true" />
        {submitting ? 'Starting…' : 'Start analysis'}
      </button>
    </form>
  )
}
