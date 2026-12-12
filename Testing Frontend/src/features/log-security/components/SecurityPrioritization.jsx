import { assessSecurityIncident } from '../lib/security'

/**
 * Security-informed stage prioritization for a single incident. Derived
 * purely from the incident's frozen evidence fields (stage criticality per
 * blueprint §6) — no new endpoint, no exploitability/reachability domain.
 */
export default function SecurityPrioritization({ detail }) {
  const a = assessSecurityIncident(detail)
  const tone =
    a.effectivePriority === 'critical'
      ? 'border-red-300 bg-red-50 text-red-700'
      : a.effectivePriority === 'high'
        ? 'border-orange-300 bg-orange-50 text-orange-700'
        : 'border-slate-200 bg-white text-slate-600'

  return (
    <div className={`rounded-md border p-3 text-sm ${tone}`}>
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold uppercase tracking-wide">Security priority</h4>
        <span className="text-xs font-semibold uppercase">{a.effectivePriority}</span>
      </div>
      <p className="mt-1 text-xs leading-relaxed">{a.note}</p>
      {a.coreStages.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {a.coreStages.map((s) => (
            <span
              key={s}
              className="rounded bg-white/60 px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-current/30"
            >
              core: {s}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}
