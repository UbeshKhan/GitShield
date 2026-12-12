/** A titled card section used across the dashboard. */
export function Section({ title, children, actions }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  )
}

export function Loading({ label = 'Loading…' }) {
  return (
    <div role="status" aria-live="polite" className="py-6 text-sm text-slate-500">
      <span className="mr-2 inline-block h-3 w-3 animate-pulse rounded-full bg-slate-400" />
      {label}
    </div>
  )
}

export function Empty({ message }) {
  return <p className="py-4 text-sm text-slate-500">{message}</p>
}

export function ErrorState({ message, onRetry }) {
  return (
    <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
      <p className="font-medium">Request failed</p>
      <p className="mt-1">{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-2 rounded border border-red-300 px-2 py-1 text-xs hover:bg-red-100"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function Disconnected({ onRetry }) {
  return (
    <div role="alert" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
      <p className="font-medium">Disconnected from backend</p>
      <p className="mt-1">
        Could not reach the LogGuard API. Check that the backend is running and the network
        connection, then retry.
      </p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-2 rounded border border-amber-300 px-2 py-1 text-xs hover:bg-amber-100"
        >
          Reconnect
        </button>
      )}
    </div>
  )
}
