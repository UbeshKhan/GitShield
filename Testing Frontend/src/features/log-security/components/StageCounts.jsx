import { deriveGeneratedCount, PIPELINE_ORDER } from '../lib/security'

/**
 * Render the pipeline log counts: generated, collected, transmitted,
 * processed, stored. `generated` is not a frozen `/health` field, so it is
 * shown only when a populated incident exposes `metrics.expected`; otherwise
 * it is marked unavailable (documented gap). The other four come from
 * `<stage>_events` in the health metrics.
 */
export default function StageCounts({ metrics, detail }) {
  const generated = deriveGeneratedCount(detail ?? null)
  const rows = [
    {
      label: 'Generated',
      value: generated,
      hint: generated == null ? 'not exposed by /health' : undefined,
    },
    ...PIPELINE_ORDER.map((stage) => ({
      label: stage,
      value: metrics[`${stage}_events`] ?? 0,
    })),
  ]

  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-5" role="list" aria-label="Pipeline log counts">
      {rows.map((row) => (
        <div
          key={row.label}
          role="listitem"
          className="rounded-md border border-slate-200 bg-white p-3 text-center"
          title={row.hint}
        >
          <div className="text-xl font-bold text-slate-800">{row.value == null ? '—' : row.value}</div>
          <div className="mt-0.5 text-xs capitalize text-slate-500">{row.label}</div>
        </div>
      ))}
    </div>
  )
}
