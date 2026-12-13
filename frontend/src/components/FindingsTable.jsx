import { useState } from 'react'
import { Bug, ChevronDown, ChevronRight } from 'lucide-react'
import SeverityBadge from './SeverityBadge.jsx'
import EmptyState from './EmptyState.jsx'

/**
 * Findings list for one report.
 *
 * Each row shows severity, title, location, category and detection source, and
 * expands to the full detail the backend stores: description, evidence,
 * explanation and suggested fix.
 *
 * Finding shape (backend `FindingOut`):
 *   { title, description, severity, category, file_path, line_number,
 *     evidence, explanation, suggested_fix, confidence, detection_source }
 *
 * `detection_source` is scanner | ai | heuristic. AI findings are unverified,
 * so they carry a different pill.
 */

const SOURCE_TONE = {
  scanner: 'good',
  heuristic: 'info',
  ai: 'purple',
}

function sourceTone(source) {
  return SOURCE_TONE[String(source || '').toLowerCase()] || 'info'
}

function keyOf(finding, index) {
  return finding.id || `${finding.file_path || 'file'}-${finding.title || 'finding'}-${index}`
}

export default function FindingsTable({ findings }) {
  const [openKey, setOpenKey] = useState(null)

  if (!findings || findings.length === 0) {
    return (
      <EmptyState
        icon={Bug}
        title="No findings to show"
        message="This filter has no findings. Change the severity or category filter, or clear the search."
      />
    )
  }

  return (
    <div>
      {findings.map((finding, index) => {
        const key = keyOf(finding, index)
        const open = openKey === key
        return (
          <article className="gs-finding" key={key}>
            <button
              type="button"
              className="gs-finding-summary"
              aria-expanded={open}
              onClick={() => setOpenKey(open ? null : key)}
            >
              <SeverityBadge severity={finding.severity} />

              <span className="gs-finding-main">
                <span className="gs-finding-title">{finding.title}</span>
                <span className="gs-finding-meta">
                  {finding.file_path ? (
                    <code className="gs-path">
                      {finding.file_path}
                      {finding.line_number ? `:${finding.line_number}` : ''}
                    </code>
                  ) : (
                    <span>no file location</span>
                  )}
                  {finding.category && <span>{finding.category}</span>}
                  {typeof finding.confidence === 'number' && (
                    <span>confidence {Math.round(finding.confidence * 100)}%</span>
                  )}
                </span>
              </span>

              <span className="gs-finding-side">
                {finding.detection_source && (
                  <span className="gs-badge" data-tone={sourceTone(finding.detection_source)}>
                    {finding.detection_source}
                  </span>
                )}
                {open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
              </span>
            </button>

            {open && (
              <div className="gs-finding-detail">
                {finding.description && (
                  <div>
                    <h4>Description</h4>
                    <p>{finding.description}</p>
                  </div>
                )}
                {finding.evidence && (
                  <div>
                    <h4>Evidence</h4>
                    <p className="gs-mono" style={{ whiteSpace: 'pre-wrap' }}>
                      {finding.evidence}
                    </p>
                  </div>
                )}
                {finding.explanation && (
                  <div>
                    <h4>Why it matters</h4>
                    <p>{finding.explanation}</p>
                  </div>
                )}
                {finding.suggested_fix && (
                  <div>
                    <h4>Suggested fix</h4>
                    <p>{finding.suggested_fix}</p>
                  </div>
                )}
              </div>
            )}
          </article>
        )
      })}
    </div>
  )
}
