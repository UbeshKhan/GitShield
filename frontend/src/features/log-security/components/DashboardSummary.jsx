import { Section, Empty } from './StateViews'

function Stat({ label, value, tone }) {
  return (
    <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-center">
      <div className={`text-2xl font-bold ${tone ?? 'text-slate-800'}`}>{value}</div>
      <div className="mt-1 text-xs uppercase tracking-wide text-slate-500">{label}</div>
    </div>
  )
}

export default function Summary({ summary }) {
  return (
    <Section
      title="Overview"
      actions={<span className="text-xs text-slate-400">updated {summary.last_update}</span>}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Stat label="Total incidents" value={summary.total_incidents} />
        <Stat label="Open incidents" value={summary.open_incidents} tone="text-sky-700" />
        <Stat
          label="High / critical"
          value={summary.high_priority}
          tone={summary.high_priority > 0 ? 'text-rose-600' : 'text-slate-800'}
        />
      </div>
      {summary.total_incidents === 0 ? (
        <Empty message="No incidents recorded yet. Ingest a batch to run detection." />
      ) : null}
    </Section>
  )
}
