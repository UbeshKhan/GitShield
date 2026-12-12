import { AlertTriangle, RotateCcw } from 'lucide-react'

/**
 * Error / failure state with an optional retry action.
 *
 * @param label   short title
 * @param message longer explanatory text
 * @param onRetry optional callback
 */
export default function ErrorState({ label = 'Something went wrong', message, onRetry }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-red-500/20 bg-red-500/5 px-6 py-12 text-center">
      <AlertTriangle className="h-8 w-8 text-red-400" />
      <div>
        <p className="text-sm font-semibold text-red-300">{label}</p>
        {message && <p className="mt-1 max-w-md text-sm text-slate-400">{message}</p>}
      </div>
      {onRetry && (
        <button onClick={onRetry} className="btn-ghost mt-2">
          <RotateCcw className="h-4 w-4" /> Retry
        </button>
      )}
    </div>
  )
}
