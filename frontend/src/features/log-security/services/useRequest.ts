import { useCallback, useEffect, useRef, useState } from 'react'
import { NetworkError } from './api'

export interface RequestState<T> {
  data: T | null
  loading: boolean
  /** HTTP error (server answered non-2xx). `null` when not an error. */
  error: string | null
  /** Network-level failure reaching no server (backend down / no route). */
  disconnected: boolean
  refetch: () => void
}

/**
 * Minimal data-fetching hook that classifies the two failure modes the
 * dashboard must show: `error` (server responded with an error) vs.
 * `disconnected` (no server reached). `fn` is re-run when `deps` change.
 */
export function useRequest<T>(fn: () => Promise<T>, deps: unknown[]): RequestState<T> {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [disconnected, setDisconnected] = useState(false)
  const [nonce, setNonce] = useState(0)
  const fnRef = useRef(fn)
  fnRef.current = fn

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    setDisconnected(false)
    fnRef.current()
      .then((result) => {
        if (!cancelled) setData(result)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (err instanceof NetworkError) setDisconnected(true)
        else setError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce])

  const refetch = useCallback(() => setNonce((n) => n + 1), [])
  return { data, loading, error, disconnected, refetch }
}
