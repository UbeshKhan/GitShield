import { computeStageDeltas } from '../lib/security'
import { Empty, Section } from './StateViews'

export default function Discrepancies({ metrics }) {
  const deltas = computeStageDeltas(metrics)
  const suspicious = deltas.filter((delta) => delta.suspicious)

  return (
    <Section title="Stage discrepancies">
      {deltas.length === 0 ? (
        <Empty message="No stage counts available." />
      ) : (
        <>
          <p className="gs-note" style={{ marginBottom: 8 }}>
            Consecutive-stage drops. The detection engine's incidents below are
            authoritative; this is a display heuristic.
          </p>
          <ul style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {deltas.map((delta) => (
              <li
                key={`${delta.from}-${delta.to}`}
                className="gs-alert"
                data-tone={delta.suspicious ? 'warn' : undefined}
                style={{ alignItems: 'center', justifyContent: 'space-between', padding: '8px 12px' }}
              >
                <span>
                  {delta.from} → {delta.to}
                </span>
                <span className="gs-mono">
                  {delta.expected} → {delta.actual}
                </span>
                {delta.missing > 0 ? (
                  <span style={{ fontWeight: 600 }}>−{delta.missing} missing</span>
                ) : (
                  <span style={{ color: 'var(--gs-accent)' }}>ok</span>
                )}
              </li>
            ))}
          </ul>
          {suspicious.length > 0 && (
            <p className="gs-note" style={{ marginTop: 8, color: 'var(--gs-warn)' }}>
              {suspicious.length} transition{suspicious.length > 1 ? 's are' : ' is'} likely losing
              events.
            </p>
          )}
        </>
      )}
    </Section>
  )
}
