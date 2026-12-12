import { computeStageDeltas } from '../lib/security'
import { Empty, Section } from './StateViews'

export default function Discrepancies({ metrics }) {
  const deltas = computeStageDeltas(metrics)
  const suspicious = deltas.filter((d) => d.suspicious)

  return (
    <Section title="Stage discrepancies">
      {deltas.length === 0 ? (
        <Empty message="No stage counts available." />
      ) : (
        <>
          <p className="mb-2 text-xs text-slate-500">
            Consecutive-stage drops. The detection engine's incidents below are
            authoritative; this is a display heuristic.
          </p>
          <div className="space-y-2">
            {deltas.map((d) => (
              <div
                key={`${d.from}-${d.to}`}
                className={`flex items-center justify-between rounded-md border px-3 py-2 text-sm ${
                  d.suspicious
                    ? 'border-orange-300 bg-orange-50'
                    : 'border-slate-200 bg-white'
                }`}
              >
                <span className="text-slate-600">
                  {d.from} → {d.to}
                </span>
                <span className="font-mono text-xs text-slate-500">
                  {d.expected} → {d.actual}
                </span>
                {d.missing > 0 ? (
                  <span
                    className={`text-xs font-semibold ${
                      d.suspicious ? 'text-orange-700' : 'text-slate-500'
                    }`}
                  >
                    −{d.missing} missing
                  </span>
                ) : (
                  <span className="text-xs text-emerald-600">ok</span>
                )}
              </div>
            ))}
          </div>
          {suspicious.length > 0 && (
            <p className="mt-2 text-xs text-orange-700">
              {suspicious.length} transition{suspicious.length > 1 ? 's are' : ' is'} likely
              losing events.
            </p>
          )}
        </>
      )}
    </Section>
  )
}
