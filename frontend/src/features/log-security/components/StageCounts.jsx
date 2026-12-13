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
    <div
      className="gs-grid"
      style={{ gridTemplateColumns: 'repeat(5, minmax(0, 1fr))', gap: 8 }}
      role="list"
      aria-label="Pipeline log counts"
    >
      {rows.map((row) => (
        <div
          key={row.label}
          role="listitem"
          className="gs-stat"
          style={{ padding: 12, gap: 4, alignItems: 'center', textAlign: 'center' }}
          title={row.hint}
        >
          <span className="gs-stat-value" style={{ fontSize: '1.3rem' }}>
            {row.value == null ? '—' : row.value}
          </span>
          <span className="gs-note" style={{ textTransform: 'capitalize' }}>
            {row.label}
          </span>
        </div>
      ))}
    </div>
  )
}
