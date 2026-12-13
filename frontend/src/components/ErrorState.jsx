import { RotateCcw, TriangleAlert } from 'lucide-react'

/**
 * Error state with an optional retry. Shows the backend message as-is so the
 * user can see what actually failed.
 */
export default function ErrorState({ label = 'Something went wrong', message, onRetry }) {
  return (
    <div className="gs-card gs-card--pad">
      <div className="gs-alert" data-tone="bad" role="alert">
        <TriangleAlert size={16} aria-hidden="true" />
        <div>
          <span className="gs-alert-title">{label}</span>
          {message && <p>{message}</p>}
          {onRetry && (
            <button type="button" onClick={onRetry} className="gs-btn gs-btn--ghost gs-btn--sm" style={{ marginTop: 10 }}>
              <RotateCcw size={13} /> Retry
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
