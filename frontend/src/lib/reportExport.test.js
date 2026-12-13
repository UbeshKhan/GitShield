import { describe, expect, it } from 'vitest'
import {
  buildReportExport,
  redactText,
  reportFileBase,
  serializeReportJson,
} from './reportExport.js'
import { buildReportPdf } from './reportPdf.js'

const NOW = new Date('2026-12-13T12:00:00.000Z')

const REPORT = {
  id: 'r1',
  repository: 'owner/repo',
  branch: 'main',
  commit_sha: 'abcdef1234567890',
  generated_at: '2026-12-13T10:00:00.000Z',
  ai_provider: 'mock',
  summary: { by_severity: { critical: 1, high: 1, medium: 0, low: 0, info: 0 }, top_severity: 'critical' },
  summary_text: 'Two findings were reported in this scan.',
  recommendations: ['Rotate the leaked credential.', 'Move the value into an environment variable.'],
  ai_disclaimer: true,
  findings: [
    {
      id: 'f2',
      title: 'Verbose error leaks stack trace',
      severity: 'High',
      category: 'quality',
      file_path: 'app/routes.py',
      line_number: 44,
      description: 'A stack trace is returned to the client.',
      suggested_fix: 'Return a generic error message.',
      confidence: 0.7,
      detection_source: 'scanner',
      extra: {},
    },
    {
      id: 'f1',
      title: 'Hardcoded credential',
      severity: 'critical',
      category: 'security',
      file_path: 'app/config.py',
      line_number: 12,
      description: 'A GitHub token ghp_ABCDEFGHIJKLMNOPQRSTUV is stored in source.',
      evidence: 'GITHUB_TOKEN = "ghp_ABCDEFGHIJKLMNOPQRSTUV"',
      explanation: 'Anyone with repository access can read the token.',
      suggested_fix: 'Read the value from the environment.',
      confidence: 0.95,
      detection_source: 'ai',
      extra: { api_key: 'sk-live-secret-value', cwe_id: 'CWE-798' },
    },
  ],
}

function pdfText(bytes) {
  let out = ''
  for (let index = 0; index < bytes.length; index += 1) {
    out += String.fromCharCode(bytes[index])
  }
  return out
}

describe('report JSON export', () => {
  it('exports findings, severity, metadata and summary statistics', () => {
    const data = buildReportExport(REPORT, { now: NOW })
    const report = data.report

    expect(data.product).toBe('GitShield')
    expect(data.document_type).toBe('security-report')
    expect(data.exported_at).toBe('2026-12-13T12:00:00.000Z')
    expect(report.repository).toBe('owner/repo')
    expect(report.branch).toBe('main')
    expect(report.commit_sha).toBe('abcdef1234567890')
    expect(report.ai_provider).toBe('mock')
    expect(report.summary_text).toMatch(/two findings/i)
    expect(report.recommendations).toHaveLength(2)

    expect(report.totals.findings).toBe(2)
    expect(report.totals.top_severity).toBe('critical')
    expect(report.totals.by_severity).toEqual({
      critical: 1,
      high: 1,
      medium: 0,
      low: 0,
      info: 0,
    })

    // Findings are sorted by severity, and the severity is normalized.
    expect(report.findings.map((finding) => finding.severity)).toEqual(['critical', 'high'])
    expect(report.findings[0].suggested_fix).toBe('Read the value from the environment.')
    expect(report.findings[0].file_path).toBe('app/config.py')
    expect(report.findings[0].line_number).toBe(12)
    expect(report.findings[1].title).toMatch(/verbose error/i)
  })

  it('never exports secret keys or token shapes', () => {
    const json = serializeReportJson(REPORT, { now: NOW })

    expect(json).not.toMatch(/ghp_[A-Za-z0-9]{10,}/)
    expect(json).not.toMatch(/sk-live-secret-value/)
    expect(json).not.toMatch(/api_key/)
    expect(json).toMatch(/\[redacted\]/)
    // Non-secret technical detail is still exported.
    expect(json).toMatch(/CWE-798/)

    expect(redactText('token = abcdef123456')).toMatch(/\[redacted\]/)
    expect(redactText('use AKIAIOSFODNN7EXAMPLE here')).toBe('use [redacted] here')
    expect(redactText('plain text stays')).toBe('plain text stays')
  })

  it('handles an empty report without missing fields', () => {
    const data = buildReportExport({ id: 'r9', repository: 'owner/empty' }, { now: NOW })
    const report = data.report

    expect(report.findings).toEqual([])
    expect(report.recommendations).toEqual([])
    expect(report.branch).toBeNull()
    expect(report.commit_sha).toBeNull()
    expect(report.summary_text).toBeNull()
    expect(report.totals.findings).toBe(0)
    expect(report.totals.top_severity).toBeNull()

    expect(() => buildReportExport(null, { now: NOW })).not.toThrow()
    expect(buildReportExport(null, { now: NOW }).report.repository).toBe('Unknown repository')
  })

  it('builds a safe file name', () => {
    expect(reportFileBase(REPORT, { now: NOW })).toBe('gitshield-owner-repo-2026-12-13')
    expect(reportFileBase({ repository: 'Owner/Repo Name' }, { now: NOW })).toBe(
      'gitshield-owner-repo-name-2026-12-13',
    )
    expect(reportFileBase({ repository: '***' }, { now: NOW })).toBe('gitshield-report-2026-12-13')
  })
})

describe('report PDF export', () => {
  it('builds a readable branded PDF with sections for each severity', () => {
    const bytes = buildReportPdf(REPORT, { now: NOW })
    const text = pdfText(bytes)

    expect(text.startsWith('%PDF-1.4')).toBe(true)
    expect(text.trimEnd().endsWith('%%EOF')).toBe(true)
    expect(text).toMatch(/\/Type \/Catalog/)
    expect(text).toMatch(/\/BaseFont \/Helvetica/)
    expect(text).toMatch(/startxref/)

    expect(text).toMatch(/\(GitShield\) Tj/)
    expect(text).toMatch(/\(SECURITY REPORT\) Tj/)
    expect(text).toMatch(/\(owner\/repo\) Tj/)
    expect(text).toMatch(/\(main\) Tj/)
    expect(text).toMatch(/2026-12-13 10:00:00 UTC/)
    expect(text).toMatch(/2026-12-13 12:00:00 UTC/)

    // Severity sections, with the findings underneath.
    expect(text).toMatch(/\(CRITICAL\) Tj/)
    expect(text).toMatch(/\(HIGH\) Tj/)
    expect(text).toMatch(/\(1\. Hardcoded credential\) Tj/)
    expect(text).toMatch(/\(1\. Verbose error leaks stack trace\) Tj/)
    expect(text).toMatch(/app\/config\.py:12/)
    expect(text).toMatch(/RECOMMENDED FIX/)
    expect(text).toMatch(/Total findings: 2/)
    expect(text).toMatch(/Page 1 of \d+/)
  })

  it('keeps secrets out of the PDF', () => {
    const text = pdfText(buildReportPdf(REPORT, { now: NOW }))
    expect(text).not.toMatch(/ghp_ABCDEFGHIJKLMNOPQRSTUV/)
    expect(text).not.toMatch(/sk-live-secret-value/)
    expect(text).toMatch(/\[redacted\]/)
  })

  it('handles an empty report', () => {
    const text = pdfText(buildReportPdf({ id: 'r9', repository: 'owner/empty' }, { now: NOW }))
    expect(text).toMatch(/No findings were recorded for this report/)
    expect(text).toMatch(/Total findings: 0/)
    expect(text).toMatch(/Page 1 of 1/)
  })

  it('adds pages and numbering for a long report', () => {
    const findings = Array.from({ length: 60 }, (_, index) => ({
      id: `f${index}`,
      title: `Finding number ${index + 1} with a long title that needs wrapping`,
      severity: 'medium',
      category: 'security',
      file_path: `src/module-${index}.js`,
      line_number: index + 1,
      description: 'A reasonably long description of the issue, written to fill several lines of text.',
      suggested_fix: 'Apply the documented fix for this issue.',
      confidence: 0.5,
      detection_source: 'scanner',
    }))

    const text = pdfText(
      buildReportPdf({ ...REPORT, findings, summary: {} }, { now: NOW }),
    )
    expect(text).toMatch(/Page 1 of (\d+)/)
    expect(text).toMatch(/Page 2 of \d+/)
    const total = text.match(/Page 1 of (\d+)/)[1]
    expect(Number(total)).toBeGreaterThan(1)
  })
})
