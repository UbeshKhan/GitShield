const SEVERITY_TONES = {
  critical: 'critical',
  high: 'high',
  medium: 'medium',
  low: 'low',
}

function asSeverity(value) {
  return ['low', 'medium', 'high', 'critical'].includes(value) ? value : 'low'
}

/** Colour-coded incident priority badge (frozen `priority` values only). */
export function SeverityBadge({ priority }) {
  const tone = SEVERITY_TONES[asSeverity(priority)]
  return (
    <span className="gs-badge" data-tone={tone}>
      {priority}
    </span>
  )
}

const STATUS_TONES = {
  open: 'info',
  in_progress: 'medium',
  closed: 'info',
}

/** Incident lifecycle status badge. */
export function StatusBadge({ status }) {
  const tone = STATUS_TONES[status] ?? 'info'
  return (
    <span className="gs-badge" data-tone={tone} style={{ textTransform: 'none' }}>
      {status}
    </span>
  )
}

/** Pipeline health status pill (frozen "healthy" / "unknown"). */
export function HealthPill({ status }) {
  const tone = status === 'healthy' ? 'good' : 'info'
  return (
    <span className="gs-badge" data-tone={tone} style={{ textTransform: 'none' }}>
      {status === 'healthy' ? 'Healthy' : status === 'unknown' ? 'No data yet' : status}
    </span>
  )
}
