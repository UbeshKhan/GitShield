/**
 * Severity pill for a finding.
 *
 * Values come straight from the backend: critical | high | medium | low | info.
 * Unknown values fall back to the neutral tone.
 */
const TONES = {
  critical: 'critical',
  high: 'high',
  medium: 'medium',
  low: 'low',
  info: 'info',
}

export default function SeverityBadge({ severity }) {
  const key = String(severity || '').toLowerCase()
  const tone = TONES[key] || 'info'
  return (
    <span className="gs-badge" data-tone={tone}>
      {severity ? String(severity) : 'unknown'}
    </span>
  )
}
