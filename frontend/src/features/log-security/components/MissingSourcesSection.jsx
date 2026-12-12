import { Section, Empty } from './StateViews'
import { SeverityBadge, StatusBadge } from './Badge'

/** Displays missing sources, silence duration, expected activity, and recovery status. */
export default function MissingSourcesSection({ incidents, onSelect, selectedId }) {
  // Filter incidents that have source_silence, volume_drop, intermittent_delivery or source_recovery
  const disappearanceIncidents = incidents.filter((inc) => {
    return inc.summary && (
      inc.summary.includes('silent') ||
      inc.summary.includes('volume drop') ||
      inc.summary.includes('Intermittent') ||
      inc.summary.includes('resumed')
    )
  })

  return (
    <Section title={`Missing Sources & Disappearance Alerts (${disappearanceIncidents.length})`}>
      {disappearanceIncidents.length === 0 ? (
        <Empty message="All log sources are active and delivering expected volume." />
      ) : (
        <ul className="divide-y divide-slate-100">
          {disappearanceIncidents.map((inc) => {
            const selected = inc.id === selectedId
            return (
              <li key={inc.id}>
                <button
                  type="button"
                  aria-label={inc.summary}
                  onClick={() => onSelect(inc.id)}
                  aria-pressed={selected}
                  className={`flex w-full items-center justify-between gap-3 rounded-md px-3 py-2.5 text-left transition hover:bg-slate-50 ${
                    selected ? 'bg-slate-50 ring-1 ring-slate-300' : ''
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-slate-800">{inc.summary}</div>
                    <div className="mt-0.5 text-xs text-slate-500">
                      detected {inc.detected_at}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusBadge status={inc.status} />
                    <SeverityBadge priority={inc.priority} />
                  </div>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </Section>
  )
}
