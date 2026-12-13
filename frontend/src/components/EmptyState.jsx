import { Inbox } from 'lucide-react'

/**
 * Empty state for a section with no data yet. Says what is missing and, when
 * given, offers the next action.
 */
export default function EmptyState({ icon: Icon = Inbox, title, message, action }) {
  return (
    <div className="gs-empty">
      <span className="gs-empty-icon">
        <Icon size={18} aria-hidden="true" />
      </span>
      {title && <p className="gs-empty-title">{title}</p>}
      {message && <p className="gs-empty-text">{message}</p>}
      {action}
    </div>
  )
}
