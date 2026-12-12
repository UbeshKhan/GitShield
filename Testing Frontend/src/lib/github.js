// Parse + validate a GitHub repository reference entered by a user.
//
// Accepts:
//   https://github.com/owner/repo
//   http(s)://github.com/owner/repo/tree/<branch>
//   github.com/owner/repo
//   owner/repo
//
// Returns { valid, owner, name, branch?, error? }. `branch` is only present
// when it was embedded in the URL (e.g. /tree/dev).
//
// The same character rules the backend uses are mirrored here so we reject
// bad input before it ever reaches the API (defense in depth — the backend
// validates too).

const IDENT = '[A-Za-z0-9_.-]+'

// owner/name shorthand
const SHORT_RE = new RegExp(`^(${IDENT})/(${IDENT})$`)
// full or scheme-less URL, optionally with a trailing path (tree, etc.)
const URL_RE = new RegExp(
  `^https?:\\/\\/(?:www\\.)?github\\.com\\/(${IDENT})\\/(${IDENT})(?:\\.git)?(?:\\/.*)?$`,
)
const TREE_RE = /\/tree\/([A-Za-z0-9_.-]+)(?:\/.*)?$/

export function parseGitHubRepo(raw) {
  const input = (raw || '').trim()
  if (!input) {
    return { valid: false, error: 'Enter a GitHub repository URL or owner/name.' }
  }

  let m = input.match(URL_RE)
  if (m) {
    const owner = m[1].toLowerCase()
    const name = m[2].toLowerCase()
    const tree = input.match(TREE_RE)
    return { valid: true, owner, name, branch: tree ? tree[1] : undefined }
  }

  m = input.match(SHORT_RE)
  if (m) {
    return { valid: true, owner: m[1].toLowerCase(), name: m[2].toLowerCase() }
  }

  return {
    valid: false,
    error: 'Not a valid GitHub repository. Use e.g. https://github.com/owner/repo',
  }
}

// The backend rejects branches starting with "/" or containing "..".
export function isSafeBranch(branch) {
  if (!branch) return true
  const b = branch.trim()
  if (!b) return true
  return !b.startsWith('/') && !b.includes('..')
}
