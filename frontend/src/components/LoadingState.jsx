import { Loader2 } from 'lucide-react'

/** Centred spinner with a message. Used while a page fetches real data. */
export default function LoadingState({ label = 'Loading…' }) {
  return (
    <div className="gs-card">
      <div className="gs-loading" role="status" aria-live="polite">
        <Loader2 size={17} className="gs-spin" aria-hidden="true" />
        {label}
      </div>
    </div>
  )
}
