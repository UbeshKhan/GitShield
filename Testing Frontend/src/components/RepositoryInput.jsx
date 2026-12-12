import { useState } from 'react'
import { GitBranch, Check, AlertCircle } from 'lucide-react'
import { parseGitHubRepo, isSafeBranch } from '../lib/github.js'

/**
 * Repository input form used to start an analysis.
 *
 * The user pastes a GitHub URL (or `owner/repo`); we parse it live and show
 * the detected owner/name/branch. An optional branch field lets the user
 * override the branch (e.g. when pasting `owner/repo` without a URL).
 *
 * onSubmit fires with a validated `{ owner, name, branch }` payload.
 */
export default function RepositoryInput({ onSubmit, submitting }) {
  const [url, setUrl] = useState('')
  const [branch, setBranch] = useState('')

  const parsed = parseGitHubRepo(url)
  const branchValid = isSafeBranch(branch)
  const canSubmit = parsed.valid && branchValid && !submitting

  function handleSubmit(e) {
    e.preventDefault()
    if (!canSubmit) return
    // Use the explicit branch field; otherwise fall back to a branch found in the URL.
    const finalBranch = branch.trim() || parsed.branch || undefined
    onSubmit({ owner: parsed.owner, name: parsed.name, branch: finalBranch })
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <div>
        <label htmlFor="repo" className="field-label">
          GitHub repository
        </label>
        <input
          id="repo"
          type="text"
          className="field-input"
          placeholder="https://github.com/owner/repo  (or owner/repo)"
          value={url}
          onChange={(e) => {
            setUrl(e.target.value)
            // Keep the branch field in sync when the URL carries /tree/<branch>.
            const p = parseGitHubRepo(e.target.value)
            if (p.valid && p.branch) setBranch(p.branch)
          }}
          autoComplete="off"
          spellCheck="false"
        />
        {parsed.valid ? (
          <p className="mt-1.5 flex items-center gap-1.5 text-xs text-accent">
            <Check className="h-3.5 w-3.5" />
            {parsed.owner}/{parsed.name}
            {parsed.branch && <> · branch {parsed.branch}</>}
          </p>
        ) : url ? (
          <p className="mt-1.5 flex items-center gap-1.5 text-xs text-red-400">
            <AlertCircle className="h-3.5 w-3.5" />
            {parsed.error}
          </p>
        ) : null}
      </div>

      <div>
        <label htmlFor="branch" className="field-label">
          Branch <span className="text-slate-600">(optional)</span>
        </label>
        <div className="flex items-center gap-2">
          <GitBranch className="h-4 w-4 shrink-0 text-slate-500" />
          <input
            id="branch"
            type="text"
            className="field-input"
            placeholder={parsed.branch ? `defaults to ${parsed.branch}` : 'default branch'}
            value={branch}
            onChange={(e) => setBranch(e.target.value)}
            autoComplete="off"
            spellCheck="false"
          />
        </div>
        {branch !== '' && !branchValid && (
          <p className="mt-1.5 text-xs text-red-400">
            Branch names cannot start with “/” or contain “..”.
          </p>
        )}
      </div>

      <button
        type="submit"
        disabled={!canSubmit}
        className="btn-primary w-full sm:w-auto sm:self-start"
      >
        {submitting ? 'Starting…' : 'Start analysis'}
      </button>
    </form>
  )
}
