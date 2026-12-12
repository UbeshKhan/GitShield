import { SeverityBadge, StatusBadge } from './Badge'
import { Empty, Section } from './StateViews'

/** Missing-log / disappearance incidents with severity, status, timestamp. */
export default function IncidentList({ incidents, selectedId, onSelect }) {
  return (
    <Section title={`Incidents (${incidents.length})`}>
      {incidents.length === 0 ? (
        <Empty message="No incidents detected. Pipeline is clean or no data ingested." />
      ) : (
        <ul className="divide-y divide-slate-100">
          {incidents.map((inc) => {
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
