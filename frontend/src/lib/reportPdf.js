// ---------------------------------------------------------------------------
// Report export (PDF).
//
// A small PDF 1.4 writer: one catalog, Helvetica (a PDF base font), one content
// stream per page. It runs in the browser and adds no dependency. Input is the
// sanitized export document from `reportExport.js`, so secrets are already
// removed before anything is drawn.
// ---------------------------------------------------------------------------

import { buildReportExport, downloadBlob, reportFileBase } from './reportExport.js'

const PAGE_WIDTH = 595
const PAGE_HEIGHT = 842
const MARGIN_LEFT = 48
const MARGIN_RIGHT = 48
const MARGIN_TOP = 56
const MARGIN_BOTTOM = 66
const CONTENT_WIDTH = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT
const RIGHT = PAGE_WIDTH - MARGIN_RIGHT

const INK = [0.07, 0.08, 0.11]
const MUTED = [0.35, 0.38, 0.43]
const FAINT = [0.55, 0.58, 0.62]
const LINE = [0.85, 0.87, 0.89]
const BRAND = [0.0, 0.6, 0.35]
const PAPER_TINT = [0.96, 0.97, 0.98]

const SEVERITY_ORDER = ['critical', 'high', 'medium', 'low', 'info']

const SEVERITY_STYLE = {
  critical: { label: 'Critical', rgb: [0.78, 0.11, 0.18] },
  high: { label: 'High', rgb: [0.82, 0.38, 0.02] },
  medium: { label: 'Medium', rgb: [0.68, 0.52, 0.0] },
  low: { label: 'Low', rgb: [0.08, 0.36, 0.7] },
  info: { label: 'Informational', rgb: [0.36, 0.38, 0.44] },
}

// Helvetica and Helvetica-Bold advance widths (per 1000 units) for ASCII 32-126.
const WIDTHS_REGULAR = [
  278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
  556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
  1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
  667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
  333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
  556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]

const WIDTHS_BOLD = [
  278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
  556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
  975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
  667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
  333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
  611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
]

/** Replace characters that the PDF base font cannot draw. */
function toWinAnsi(value) {
  return String(value)
    .replace(/[\u2018\u2019\u201a\u201b]/g, "'")
    .replace(/[\u201c\u201d\u201e]/g, '"')
    .replace(/[\u2013\u2014]/g, '-')
    .replace(/\u2026/g, '...')
    .replace(/[\u00a0\u2009\u202f]/g, ' ')
    .replace(/[\u2022\u00b7]/g, '-')
    .replace(/[^\x20-\x7e\xa0-\xff]/g, '?')
}

/** Escape a string for the PDF `(...)` string syntax. */
function escapePdfString(value) {
  return toWinAnsi(value).replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)')
}

function measure(value, size, bold = false) {
  const widths = bold ? WIDTHS_BOLD : WIDTHS_REGULAR
  let total = 0
  for (const char of toWinAnsi(value)) {
    const code = char.charCodeAt(0)
    const index = code - 32
    total += index >= 0 && index < widths.length ? widths[index] : 556
  }
  return (total / 1000) * size
}

/** Greedy word wrap against a measured width. */
function wrapText(value, maxWidth, size, bold = false) {
  const text = String(value === null || value === undefined ? '' : value)
    .replace(/\r\n?/g, '\n')
    .split('\n')
  const lines = []

  text.forEach((block) => {
    const words = block.split(/\s+/).filter(Boolean)
    if (words.length === 0) {
      lines.push('')
      return
    }
    let current = ''
    words.forEach((word) => {
      const candidate = current ? `${current} ${word}` : word
      if (measure(candidate, size, bold) <= maxWidth) {
        current = candidate
        return
      }
      if (current) lines.push(current)
      // A single word longer than the line is split on characters.
      let rest = word
      while (measure(rest, size, bold) > maxWidth && rest.length > 1) {
        let cut = rest.length - 1
        while (cut > 1 && measure(rest.slice(0, cut), size, bold) > maxWidth) cut -= 1
        lines.push(rest.slice(0, cut))
        rest = rest.slice(cut)
      }
      current = rest
    })
    if (current) lines.push(current)
  })

  return lines
}

function rgb(color) {
  return `${color[0]} ${color[1]} ${color[2]}`
}

/** A page canvas that writes PDF operators top-down and breaks pages itself. */
function createCanvas() {
  const pages = []
  let ops = []
  let cursor = MARGIN_TOP

  const bottom = PAGE_HEIGHT - MARGIN_BOTTOM
  const py = (y) => (PAGE_HEIGHT - y).toFixed(2)

  function finishPage() {
    if (ops.length > 0) pages.push(ops.join('\n'))
    ops = []
    cursor = MARGIN_TOP
  }

  function breakPage() {
    finishPage()
  }

  function space(amount) {
    cursor += amount
  }

  function ensure(height) {
    if (cursor + height > bottom) breakPage()
  }

  function text(value, { x = MARGIN_LEFT, y, size = 10, bold = false, color = INK } = {}) {
    const content = toWinAnsi(value)
    if (!content) return
    const baseline = y === undefined ? cursor : y
    ops.push(
      `BT /${bold ? 'F2' : 'F1'} ${size} Tf ${rgb(color)} rg ` +
        `1 0 0 1 ${x} ${py(baseline)} Tm (${escapePdfString(content)}) Tj ET`,
    )
  }

  function textRight(value, { right = RIGHT, y, size = 10, bold = false, color = INK } = {}) {
    text(value, { x: right - measure(value, size, bold), y, size, bold, color })
  }

  function rule(y = cursor, { from = MARGIN_LEFT, to = RIGHT, color = LINE, width = 0.7 } = {}) {
    ops.push(`q ${rgb(color)} RG ${width} w ${from} ${py(y)} m ${to} ${py(y)} l S Q`)
  }

  function rect({ x = MARGIN_LEFT, y, width, height, color }) {
    ops.push(`q ${rgb(color)} rg ${x} ${(PAGE_HEIGHT - y - height).toFixed(2)} ${width} ${height} re f Q`)
  }

  function polygon(points, color) {
    const path = points
      .map(([x, y], index) => `${x} ${py(y)} ${index === 0 ? 'm' : 'l'}`)
      .join(' ')
    ops.push(`q ${rgb(color)} rg ${path} h f Q`)
  }

  function paragraph(
    value,
    { size = 9.5, bold = false, color = MUTED, indent = 0, leading = size * 1.55, gap = 0 } = {},
  ) {
    const lines = wrapText(value, CONTENT_WIDTH - indent, size, bold)
    lines.forEach((line) => {
      if (cursor + leading > bottom) breakPage()
      if (line) text(line, { x: MARGIN_LEFT + indent, size, bold, color })
      cursor += leading
    })
    cursor += gap
  }

  return {
    get cursor() {
      return cursor
    },
    text,
    textRight,
    rule,
    rect,
    polygon,
    paragraph,
    space,
    ensure,
    breakPage,
    finish() {
      finishPage()
      return pages
    },
  }
}

function drawShield(canvas, x, top) {
  // A shield outline: flat top, shoulders, and a rounded point at the bottom.
  canvas.polygon(
    [
      [x, top],
      [x + 26, top],
      [x + 26, top + 14],
      [x + 13, top + 30],
      [x, top + 14],
    ],
    BRAND,
  )
  // A white check inside the shield.
  canvas.polygon(
    [
      [x + 7, top + 14],
      [x + 11, top + 18.5],
      [x + 20, top + 8.5],
      [x + 17.6, top + 6.4],
      [x + 11, top + 13.6],
      [x + 9.2, top + 12],
    ],
    [1, 1, 1],
  )
}

function formatDate(value) {
  if (!value) return 'Not recorded'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toISOString().replace('T', ' ').replace(/\.\d+Z$/, ' UTC')
}

function metaValue(value, fallback = 'Not recorded') {
  if (value === null || value === undefined || value === '') return fallback
  return String(value)
}

function drawHeader(canvas, report, exportedAt) {
  drawShield(canvas, MARGIN_LEFT, 56)
  canvas.text('GitShield', { x: MARGIN_LEFT + 38, y: 74, size: 19, bold: true, color: INK })
  canvas.text('SECURITY REPORT', {
    x: MARGIN_LEFT + 38,
    y: 88,
    size: 7.5,
    bold: true,
    color: BRAND,
  })

  canvas.textRight(`Report ID: ${metaValue(report.id, '-')}`, {
    y: 68,
    size: 8.5,
    color: MUTED,
  })
  canvas.textRight(`Exported: ${formatDate(exportedAt)}`, { y: 82, size: 8.5, color: MUTED })

  canvas.rule(104)

  canvas.text('Security report', { y: 128, size: 21, bold: true, color: INK })
  canvas.text(report.repository, { y: 148, size: 11.5, bold: true, color: BRAND })
  canvas.space(170 - canvas.cursor)
}

function drawMetaGrid(canvas, report) {
  const entries = [
    ['Repository', report.repository],
    ['Branch', metaValue(report.branch, 'default')],
    ['Commit', report.commit_sha ? report.commit_sha.slice(0, 12) : 'Not recorded'],
    ['Generated', formatDate(report.generated_at)],
    ['Provider', metaValue(report.ai_provider, 'Not recorded')],
    ['Exported', formatDate(report.exported_at)],
  ]

  const rowHeight = 26
  const columnWidth = CONTENT_WIDTH / 2
  const firstLabel = canvas.cursor + 12

  entries.forEach((entry, index) => {
    const x = MARGIN_LEFT + (index % 2) * columnWidth
    const labelY = firstLabel + Math.floor(index / 2) * rowHeight
    canvas.text(entry[0], { x, y: labelY, size: 7, bold: true, color: FAINT })
    canvas.text(String(entry[1]), { x, y: labelY + 12, size: 9, color: INK })
  })

  const rows = Math.ceil(entries.length / 2)
  canvas.space(firstLabel + (rows - 1) * rowHeight + 12 + 8 - canvas.cursor)
  canvas.rule()
  canvas.space(18)
}

function drawSectionTitle(canvas, label, note) {
  canvas.ensure(48)
  canvas.space(16)
  canvas.rect({ y: canvas.cursor - 8, width: 3, height: 11, color: BRAND })
  canvas.text(label.toUpperCase(), { x: MARGIN_LEFT + 10, size: 8.5, bold: true, color: INK })
  if (note) {
    canvas.textRight(note, { y: canvas.cursor, size: 8, color: FAINT })
  }
  canvas.space(16)
}

function drawTotals(canvas, totals) {
  const rows = SEVERITY_ORDER.map((severity) => ({
    severity,
    count: totals.by_severity[severity] || 0,
  }))
  const max = Math.max(1, ...rows.map((row) => row.count))
  const barX = MARGIN_LEFT + 110
  const barWidth = 200

  canvas.space(2)
  rows.forEach((row) => {
    const style = SEVERITY_STYLE[row.severity]
    canvas.ensure(16)
    canvas.rect({ y: canvas.cursor - 7, width: 6, height: 6, color: style.rgb })
    canvas.text(style.label, { x: MARGIN_LEFT + 14, size: 9, color: INK })
    canvas.textRight(String(row.count), { right: barX + barWidth + 26, size: 9, bold: true, color: INK })
    canvas.rect({ x: barX, y: canvas.cursor - 6, width: barWidth, height: 4, color: PAPER_TINT })
    if (row.count > 0) {
      canvas.rect({
        x: barX,
        y: canvas.cursor - 6,
        width: Math.max(2, (row.count / max) * barWidth),
        height: 4,
        color: style.rgb,
      })
    }
    canvas.space(16)
  })
  canvas.space(4)
}

function drawRecommendations(canvas, recommendations) {
  if (recommendations.length === 0) {
    canvas.paragraph('No recommendations were recorded for this report.', { color: MUTED })
    return
  }
  recommendations.forEach((entry, index) => {
    canvas.ensure(24)
    canvas.text(`${String(index + 1).padStart(2, '0')}`, {
      size: 8.5,
      bold: true,
      color: BRAND,
    })
    canvas.paragraph(entry, { indent: 22, size: 9.5, color: INK, gap: 4 })
  })
}

function drawFinding(canvas, finding, index) {
  canvas.ensure(58)

  const location = finding.file_path
    ? `${finding.file_path}${finding.line_number ? `:${finding.line_number}` : ''}`
    : null
  const meta = [
    finding.category ? finding.category : null,
    location,
    finding.confidence === null ? null : `confidence ${Math.round(finding.confidence * 100)}%`,
    finding.detection_source ? `source ${finding.detection_source}` : null,
  ].filter(Boolean)

  canvas.text(`${index}. ${finding.title}`, { size: 10.5, bold: true, color: INK })
  canvas.space(13)
  if (meta.length > 0) {
    canvas.paragraph(meta.join('  |  '), { size: 8, color: FAINT, gap: 2 })
  }
  if (finding.description) {
    canvas.paragraph(finding.description, { size: 9, color: MUTED })
  }
  if (finding.evidence) {
    canvas.paragraph('EVIDENCE', { size: 7, bold: true, color: FAINT, gap: 1 })
    canvas.paragraph(finding.evidence, { size: 8.5, color: MUTED, indent: 8, gap: 2 })
  }
  if (finding.explanation) {
    canvas.paragraph('WHY IT MATTERS', { size: 7, bold: true, color: FAINT, gap: 1 })
    canvas.paragraph(finding.explanation, { size: 9, color: MUTED, gap: 2 })
  }
  if (finding.suggested_fix) {
    canvas.paragraph('RECOMMENDED FIX', { size: 7, bold: true, color: BRAND, gap: 1 })
    canvas.paragraph(finding.suggested_fix, { size: 9, color: INK, gap: 2 })
  }
  canvas.space(6)
  canvas.rule()
  canvas.space(12)
}

function drawFindings(canvas, report) {
  const findings = report.findings

  if (findings.length === 0) {
    drawSectionTitle(canvas, 'Findings', '0 findings')
    canvas.paragraph(
      'No findings were recorded for this report. The scan finished without reporting an issue.',
      { color: MUTED },
    )
    return
  }

  SEVERITY_ORDER.forEach((severity) => {
    const group = findings.filter((finding) => finding.severity === severity)
    if (group.length === 0) return
    const style = SEVERITY_STYLE[severity]
    // Keep a severity heading with its first finding instead of orphaning it.
    canvas.ensure(120)
    drawSectionTitle(
      canvas,
      style.label,
      `${group.length} finding${group.length === 1 ? '' : 's'}`,
    )
    group.forEach((finding, index) => drawFinding(canvas, finding, index + 1))
  })
}

function hasAiFindings(report) {
  return report.findings.some(
    (finding) => String(finding.detection_source || '').toLowerCase() === 'ai',
  )
}

/** Build the report PDF as bytes. Pure function, safe to call in tests. */
export function buildReportPdf(report, { now = new Date() } = {}) {
  const data = buildReportExport(report, { now })
  const exported = data.report

  const canvas = createCanvas()
  drawHeader(canvas, exported, data.exported_at)
  drawMetaGrid(canvas, { ...exported, exported_at: data.exported_at })

  drawSectionTitle(canvas, 'Summary')
  canvas.paragraph(
    exported.summary_text || 'No summary text was recorded for this report.',
    { size: 9.5, color: MUTED, gap: 4 },
  )
  canvas.paragraph(
    `Total findings: ${exported.totals.findings}. Top severity: ${
      exported.totals.top_severity
        ? SEVERITY_STYLE[exported.totals.top_severity].label
        : 'none'
    }.`,
    { size: 8.5, color: FAINT, gap: 2 },
  )

  drawSectionTitle(canvas, 'Severity overview')
  drawTotals(canvas, exported.totals)

  drawSectionTitle(canvas, 'Recommendations')
  drawRecommendations(canvas, exported.recommendations)

  drawFindings(canvas, exported)

  if (hasAiFindings(exported) && exported.ai_disclaimer) {
    drawSectionTitle(canvas, 'Disclaimer')
    canvas.paragraph(
      'Findings produced by the AI model are unverified. Confirm each one before you act on it.',
      { size: 8.5, color: MUTED },
    )
  }

  const pages = canvas.finish()
  return assemblePdf(pages, exported.repository)
}

function footerOps(index, total, repository) {
  const left = `GitShield  |  Security report  |  ${toWinAnsi(repository)}`
  const right = `Page ${index} of ${total}`
  return [
    `q ${rgb(LINE)} RG 0.7 w ${MARGIN_LEFT} 42 m ${RIGHT} 42 l S Q`,
    `BT /F1 7.5 Tf ${rgb(FAINT)} rg 1 0 0 1 ${MARGIN_LEFT} 30 Tm (${escapePdfString(left)}) Tj ET`,
    `BT /F1 7.5 Tf ${rgb(FAINT)} rg 1 0 0 1 ${(
      RIGHT - measure(right, 7.5)
    ).toFixed(2)} 30 Tm (${escapePdfString(right)}) Tj ET`,
  ].join('\n')
}

/** Wrap the page streams in the PDF file structure with an xref table. */
function assemblePdf(pageContents, repository) {
  const pages = pageContents.length > 0 ? pageContents : ['']
  const objects = []

  // 1 catalog, 2 page tree, 3 regular font, 4 bold font, then page/content pairs.
  objects[0] = '<< /Type /Catalog /Pages 2 0 R >>'
  objects[2] =
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'
  objects[3] =
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>'

  const kids = []
  pages.forEach((content, index) => {
    const pageNumber = 5 + index * 2
    const body = `${content}\n${footerOps(index + 1, pages.length, repository)}`
    kids.push(`${pageNumber} 0 R`)
    objects[pageNumber - 1] =
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${PAGE_WIDTH} ${PAGE_HEIGHT}] ` +
      `/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${pageNumber + 1} 0 R >>`
    objects[pageNumber] = `<< /Length ${body.length} >>\nstream\n${body}\nendstream`
  })

  objects[1] = `<< /Type /Pages /Kids [${kids.join(' ')}] /Count ${pages.length} >>`

  let out = '%PDF-1.4\n%\u00e2\u00e3\u00cf\u00d3\n'
  const offsets = []
  objects.forEach((body, index) => {
    offsets.push(out.length)
    out += `${index + 1} 0 obj\n${body}\nendobj\n`
  })

  const xref = out.length
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`
  offsets.forEach((offset) => {
    out += `${String(offset).padStart(10, '0')} 00000 n \n`
  })
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`

  const bytes = new Uint8Array(out.length)
  for (let index = 0; index < out.length; index += 1) {
    bytes[index] = out.charCodeAt(index) & 0xff
  }
  return bytes
}

/** Download the report as a PDF file. Runs entirely in the browser. */
export function exportReportPdf(report, options = {}) {
  const bytes = buildReportPdf(report, options)
  const filename = `${reportFileBase(report, options)}-security-report.pdf`
  downloadBlob(new Blob([bytes], { type: 'application/pdf' }), filename)
  return { filename, bytes }
}
