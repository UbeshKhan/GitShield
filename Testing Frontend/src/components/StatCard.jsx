/**
 * A dashboard stat card: icon, big number, and a label.
 *
 * @param icon    a lucide icon component (e.g. Activity)
 * @param label   caption under the number
 * @param value   the main value (string | number | ReactNode)
 * @param tone    optional color for the value: 'default' | 'good' | 'bad' | 'accent'
 */
export default function StatCard({ icon: Icon, label, value, tone = 'default', hint }) {
  const toneClass = {
    default: 'text-slate-100',
    good: 'text-accent',
    bad: 'text-red-400',
    accent: 'text-accent',
  }[tone]

  return (
    <div className="card flex items-center gap-4 p-5">
      {Icon && (
        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-ink-800 text-accent">
          <Icon className="h-5 w-5" />
        </div>
      )}
      <div className="min-w-0">
        <p className={`truncate text-2xl font-semibold ${toneClass}`}>{value}</p>
        <p className="truncate text-xs uppercase tracking-wider text-slate-500">
          {label}
          {hint && <span className="normal-case text-slate-600"> · {hint}</span>}
        </p>
      </div>
    </div>
  )
}
