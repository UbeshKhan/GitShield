// ---------------------------------------------------------------------------
// Report export (JSON).
//
// The export is built from the report that is already on screen, so it needs no
// backend call and no new dependency. Every value is copied through
// `sanitize`, which removes secret-looking keys and masks token patterns in
// free text. That keeps API keys, credentials and tokens out of the file.
// ---------------------------------------------------------------------------

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']

const SEVERITY_RANK = { critical: 0, high: 1, medium: 2, low: 3, info: 4 }

// Keys whose value must never be exported, whatever it holds.
const SENSITIVE_KEY =
  /(api[_-]?key|apikey|access[_-]?key|auth[_-]?key|private[_-]?key|token|secret|password|passwd|credential|authorization|cookie|session)/i

// Token shapes found inside normal text (a finding may quote a live secret).
const TEXT_SECRETS = [
  [/\bgh[pousr]_[A-Za-z0-9]{10,}/g, '[redacted]'],
  [/\bgithub_pat_[A-Za-z0-9_]{10,}/g, '[redacted]'],
  [/\bsk-[A-Za-z0-9_-]{10,}/g, '[redacted]'],
  [/\bxox[baprs]-[A-Za-z0-9-]{8,}/g, '[redacted]'],
  [/\bAKIA[0-9A-Z]{12,}/g, '[redacted]'],
  [/\bAIza[0-9A-Za-z_-]{20,}/g, '[redacted]'],
  [/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}/g, '[redacted]'],
  [/\b(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}/gi, '$1[redacted]'],
  [
    /\b((?:api[_-]?key|apikey|access[_-]?token|token|secret|password|passwd)\s*[:=]\s*)("?)[^\s"',;]{4,}/gi,
    '$1$2[redacted]',
  ],
]

/** Mask secret-looking values inside plain text. */
export function redactText(value) {
  if (typeof value !== 'string') return value
  return TEXT_SECRETS.reduce((text, [pattern, replacement]) => text.replace(pattern, replacement), value)
}

/** Deep copy `value`, dropping sensitive keys and masking tokens in strings. */
export function sanitize(value, key) {
  if (key && SENSITIVE_KEY.test(key)) return undefined
  if (Array.isArray(value)) {
    return value.map((entry) => sanitize(entry)).filter((entry) => entry !== undefined)
  }
  if (value && typeof value === 'object') {
    const out = {}
    Object.keys(value).forEach((name) => {
      const clean = sanitize(value[name], name)
      if (clean !== undefined) out[name] = clean
    })
    return out
  }
  if (typeof value === 'string') return redactText(value)
  if (typeof value === 'number' && !Number.isFinite(value)) return null
  return value
}

function text(value, fallback = '') {
  if (value === null || value === undefined) return fallback
  const clean = redactText(String(value)).trim()
  return clean
}

function optionalText(value) {
  const clean = text(value)
  return clean ? clean : null
}

function normalizeSeverity(value) {
  const key = String(value || '').toLowerCase()
  return SEVERITIES.includes(key) ? key : 'info'
}

function countBySeverity(findings) {
  const counts = {}
  SEVERITIES.forEach((severity) => {
    counts[severity] = 0
  })
  findings.forEach((finding) => {
    counts[finding.severity] += 1
  })
  return counts
}

function normalizeFinding(finding, index) {
  const clean = sanitize(finding || {}) || {}
  const confidence = Number(clean.confidence)
  return {
    id: text(clean.id) || `finding-${index + 1}`,
    title: text(clean.title) || 'Untitled finding',
    severity: normalizeSeverity(clean.severity),
    category: optionalText(clean.category),
    file_path: optionalText(clean.file_path),
    line_number:
      clean.line_number === null || clean.line_number === undefined
        ? null
        : Number(clean.line_number),
    description: optionalText(clean.description),
    evidence: optionalText(clean.evidence),
    explanation: optionalText(clean.explanation),
    suggested_fix: optionalText(clean.suggested_fix),
    confidence: Number.isFinite(confidence) ? confidence : null,
    detection_source: optionalText(clean.detection_source) || 'scanner',
    extra: clean.extra && typeof clean.extra === 'object' ? clean.extra : {},
  }
}

function sortFindings(findings) {
  return [...findings].sort((a, b) => {
    const rank = SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity]
    if (rank !== 0) return rank
    return String(a.file_path || '').localeCompare(String(b.file_path || ''))
  })
}

/**
 * Build the structured export for one report.
 *
 * Missing sections (no summary, no findings, no recommendations) become empty
 * values instead of throwing, so an empty report still exports cleanly.
 */
export function buildReportExport(report, { now = new Date() } = {}) {
  const source = report || {}
  const summary = source.summary && typeof source.summary === 'object' ? source.summary : {}

  const findings = sortFindings(
    (Array.isArray(source.findings) ? source.findings : []).map(normalizeFinding),
  )

  const bySeverity = countBySeverity(findings)
  const hasFindings = findings.length > 0
  const summaryCounts =
    summary.by_severity && typeof summary.by_severity === 'object' ? summary.by_severity : null

  SEVERITIES.forEach((severity) => {
    if (!hasFindings && summaryCounts) {
      bySeverity[severity] = Number(summaryCounts[severity]) || 0
    }
  })

  const total =
    findings.length ||
    Number(summary.total_findings ?? source.total_findings) ||
    SEVERITIES.reduce((sum, severity) => sum + bySeverity[severity], 0)

  const top =
    SEVERITIES.find((severity) => bySeverity[severity] > 0) ||
    (summary.top_severity ? normalizeSeverity(summary.top_severity) : null) ||
    (source.top_severity ? normalizeSeverity(source.top_severity) : null)

  const recommendations = (Array.isArray(source.recommendations) ? source.recommendations : [])
    .map((entry) => text(entry))
    .filter(Boolean)

  return {
    schema_version: 1,
    product: 'GitShield',
    document_type: 'security-report',
    exported_at: new Date(now).toISOString(),
    report: {
      id: text(source.id) || null,
      repository: text(source.repository) || 'Unknown repository',
      branch: optionalText(source.branch),
      commit_sha: optionalText(source.commit_sha),
      generated_at: optionalText(source.generated_at),
      generated_by: optionalText(source.generated_by) || 'gitshield',
      ai_provider: optionalText(source.ai_provider),
      summary_text: optionalText(source.summary_text),
      ai_disclaimer: Boolean(source.ai_disclaimer),
      totals: {
        findings: total,
        top_severity: top || null,
        by_severity: bySeverity,
      },
      recommendations,
      findings,
    },
  }
}

/** Pretty JSON text of the export document. */
export function serializeReportJson(report, options) {
  return `${JSON.stringify(buildReportExport(report, options), null, 2)}\n`
}

/** File name stem, e.g. `gitshield-owner-repo-2026-12-13`. */
export function reportFileBase(report, { now = new Date() } = {}) {
  const source = report || {}
  const slug = String(source.repository || 'report')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  const generated = source.generated_at ? new Date(source.generated_at) : null
  const date =
    generated && !Number.isNaN(generated.getTime()) ? generated : new Date(now)
  const stamp = date.toISOString().slice(0, 10)
  return `gitshield-${slug || 'report'}-${stamp}`
}

/** Save a Blob through a temporary link. Runs entirely in the browser. */
export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  // Give the browser a tick to start the download before releasing the URL.
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Download the report as a JSON file. Returns the exported document. */
export function exportReportJson(report, options = {}) {
  const data = buildReportExport(report, options)
  const filename = `${reportFileBase(report, options)}-security-report.json`
  const blob = new Blob([`${JSON.stringify(data, null, 2)}\n`], {
    type: 'application/json',
  })
  downloadBlob(blob, filename)
  return { filename, data }
}
