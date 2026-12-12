const SEVERITY_STYLES = {
  critical: 'bg-red-50 text-red-700 border-red-200',
  high: 'bg-orange-50 text-orange-700 border-orange-200',
  medium: 'bg-amber-50 text-amber-700 border-amber-200',
  low: 'bg-slate-100 text-slate-600 border-slate-200',
}

function asSeverity(value) {
  return ['low', 'medium', 'high', 'critical'].includes(value) ? value : 'low'
}

/** Colour-coded incident priority badge (frozen `priority` values only). */
export function SeverityBadge({ priority }) {
  const sev = asSeverity(priority)
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-semibold uppercase ${SEVERITY_STYLES[sev]}`}
    >
      {priority}
    </span>
  )
}

const STATUS_STYLES = {
  open: 'bg-sky-50 text-sky-700 border-sky-200',
  in_progress: 'bg-amber-50 text-amber-700 border-amber-200',
  closed: 'bg-slate-100 text-slate-600 border-slate-200',
}

/** Incident lifecycle status badge. */
export function StatusBadge({ status }) {
  const cls = STATUS_STYLES[status] ?? 'bg-slate-100 text-slate-600 border-slate-200'
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${cls}`}>
      {status}
    </span>
  )
}

/** Pipeline health status pill (frozen "healthy" / "unknown"). */
export function HealthPill({ status }) {
  const map = {
    healthy: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    unknown: 'bg-slate-100 text-slate-500 border-slate-200',
  }
  const cls = map[status] ?? 'bg-slate-100 text-slate-500 border-slate-200'
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${cls}`}>
      {status === 'healthy' ? 'Healthy' : status === 'unknown' ? 'No data yet' : status}
    </span>
  )
}
