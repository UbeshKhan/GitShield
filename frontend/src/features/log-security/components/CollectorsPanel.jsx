import { Empty, Section } from './StateViews'

/** Registered Vector / synthetic collectors (matrix A9: api_endpoint optional). */
export default function CollectorsPanel({ collectors }) {
  return (
    <Section title="Collectors">
      {collectors.length === 0 ? (
        <Empty message="No collectors registered." />
      ) : (
        <ul className="space-y-2">
          {collectors.map((c) => (
            <li key={c.id} className="rounded-md border border-slate-200 bg-white p-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-medium text-slate-800">{c.name}</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] uppercase">
                  {c.type}
                </span>
              </div>
              <div className="mt-1 text-slate-500">
                {c.host}:<span className="font-mono">{c.metrics_endpoint}</span>
              </div>
              {c.last_seen && (
                <div className="mt-0.5 text-[11px] text-slate-400">last seen {c.last_seen}</div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}
