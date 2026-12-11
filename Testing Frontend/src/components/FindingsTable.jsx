import { FileCode } from 'lucide-react'
import SeverityBadge from './SeverityBadge.jsx'

/**
 * Renders a list of backend findings in a scrollable table.
 *
 * Each finding object mirrors the backend `FindingOut` schema:
 *   { title, description, severity, category, file_path, line_number,
 *     evidence, explanation, suggested_fix, confidence, detection_source }
 *
 * `detection_source` is one of: scanner | ai | heuristic.
 * An `ai` finding is produced by the LLM and is unverified — we say so.
 */

function sourcePill(source) {
  const key = String(source || '').toLowerCase()
  const map = {
    scanner: 'border-accent/40 bg-accent/10 text-accent',
    heuristic: 'border-sky-500/30 bg-sky-500/10 text-sky-400',
    ai: 'border-purple-500/30 bg-purple-500/10 text-purple-300',
  }
  const cls = map[key] || 'border-ink-700 bg-ink-800 text-slate-400'
  return (
    <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] ${cls}`}>
      {source || 'unknown'}
    </span>
  )
}

export default function FindingsTable({ findings }) {
  if (!findings || findings.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-2 py-12 text-slate-500">
        <FileCode className="h-6 w-6" />
        <p className="text-sm">No findings to show.</p>
      </div>
    )
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-ink-800">
      <table className="min-w-full text-sm">
        <thead>
          <tr className="border-b border-ink-800 bg-ink-900 text-left text-xs uppercase tracking-wider text-slate-500">
            <th className="px-4 py-3 font-medium">Title</th>
            <th className="px-4 py-3 font-medium">Severity</th>
            <th className="px-4 py-3 font-medium">Category</th>
            <th className="px-4 py-3 font-medium">Location</th>
            <th className="px-4 py-3 font-medium">Description</th>
            <th className="px-4 py-3 font-medium">Suggested fix</th>
            <th className="px-4 py-3 font-medium">Conf.</th>
            <th className="px-4 py-3 font-medium">Source</th>
          </tr>
        </thead>
        <tbody>
          {findings.map((f, i) => (
            <tr key={f.id || i} className="border-b border-ink-800/60 last:border-0 hover:bg-ink-900/50">
              <td className="max-w-[220px] px-4 py-3 align-top">
                <span className="font-medium text-slate-100">{f.title}</span>
              </td>
              <td className="px-4 py-3 align-top">
                <SeverityBadge severity={f.severity} />
              </td>
              <td className="px-4 py-3 align-top text-slate-400">{f.category || '—'}</td>
              <td className="px-4 py-3 align-top">
                <code className="break-all rounded bg-ink-900 px-1.5 py-0.5 text-xs text-slate-300">
                  {f.file_path || 'n/a'}
                  {f.line_number ? `:${f.line_number}` : ''}
                </code>
              </td>
              <td className="max-w-[320px] px-4 py-3 align-top text-slate-400">
                <span className="line-clamp-2">{f.description}</span>
              </td>
              <td className="max-w-[320px] px-4 py-3 align-top text-slate-400">
                <span className="line-clamp-2">{f.suggested_fix || '—'}</span>
              </td>
              <td className="px-4 py-3 align-top text-slate-400">
                {typeof f.confidence === 'number' ? `${Math.round(f.confidence * 100)}%` : '—'}
              </td>
              <td className="px-4 py-3 align-top">{sourcePill(f.detection_source)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
