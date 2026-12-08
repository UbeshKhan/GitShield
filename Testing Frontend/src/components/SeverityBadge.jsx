/**
 * A small pill that shows a finding's severity with a color.
 *
 * Severity values come straight from the backend:
 *   critical | high | medium | low | info
 * Unknown values fall back to a neutral style.
 */
const STYLES = {
  critical: 'border-red-500/30 bg-red-500/15 text-red-400',
  high: 'border-orange-500/30 bg-orange-500/15 text-orange-400',
  medium: 'border-yellow-500/30 bg-yellow-500/15 text-yellow-400',
  low: 'border-sky-500/30 bg-sky-500/15 text-sky-400',
  info: 'border-slate-500/30 bg-slate-500/15 text-slate-400',
}

export default function SeverityBadge({ severity }) {
  const key = String(severity || '').toLowerCase()
  const cls = STYLES[key] || STYLES.info
  const label = severity ? String(severity) : 'unknown'
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${cls}`}
    >
      {label}
    </span>
  )
}
