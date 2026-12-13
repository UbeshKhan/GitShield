/**
 * Shared surfaces for the LogGuard panels.
 *
 * All of them now use the application design system, so LogGuard reads as part
 * of GitShield rather than a separate light-theme tool. The wording of every
 * message is unchanged, because the tests and the backend contract depend on it.
 */
export function Section({ title, children, actions }) {
  return (
    <section className="gs-card">
      <header className="gs-card-head">
        <h2 className="gs-card-title">{title}</h2>
        {actions}
      </header>
      <div className="gs-card-body">{children}</div>
    </section>
  )
}

export function Loading({ label = 'Loading…' }) {
  return (
    <div role="status" aria-live="polite" className="gs-loading" style={{ padding: '22px 0' }}>
      {label}
    </div>
  )
}

export function Empty({ message }) {
  return <p className="gs-note">{message}</p>
}

export function ErrorState({ message, onRetry }) {
  return (
    <div role="alert" className="gs-alert" data-tone="bad">
      <div>
        <span className="gs-alert-title">Request failed</span>
        <p>{message}</p>
        {onRetry && (
          <button type="button" onClick={onRetry} className="gs-btn gs-btn--ghost gs-btn--sm" style={{ marginTop: 8 }}>
            Retry
          </button>
        )}
      </div>
    </div>
  )
}

export function Disconnected({ onRetry }) {
  return (
    <div role="alert" className="gs-alert" data-tone="warn">
      <div>
        <span className="gs-alert-title">Disconnected from backend</span>
        <p>
          Could not reach the LogGuard API. Check that the backend is running and the network
          connection, then retry.
        </p>
        {onRetry && (
          <button type="button" onClick={onRetry} className="gs-btn gs-btn--ghost gs-btn--sm" style={{ marginTop: 8 }}>
            Reconnect
          </button>
        )}
      </div>
    </div>
  )
}
