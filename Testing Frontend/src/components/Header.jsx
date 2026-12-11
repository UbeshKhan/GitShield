import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Link } from 'react-router-dom'
import { Wifi, WifiOff } from 'lucide-react'
import { api } from '../services/api.js'

// Header for each known route so the title stays in sync with the sidebar.
const TITLES = [
  { match: (p) => p === '/', title: 'Dashboard' },
  { match: (p) => p === '/analysis/new', title: 'Repository Analysis' },
  { match: (p) => p.startsWith('/analysis/'), title: 'Analysis Progress' },
  { match: (p) => p === '/findings', title: 'Findings' },
  { match: (p) => p === '/reports', title: 'Reports' },
  { match: (p) => p === '/settings', title: 'Settings' },
]

function titleFor(pathname) {
  const found = TITLES.find((t) => t.match(pathname))
  return found ? found.title : 'GitShield'
}

export default function Header() {
  const location = useLocation()
  const [status, setStatus] = useState('checking') // checking | online | offline
  const [meta, setMeta] = useState(null)

  useEffect(() => {
    let alive = true
    async function check() {
      try {
        const h = await api.health()
        const m = await api.meta().catch(() => null)
        if (!alive) return
        setStatus('online')
        setMeta(m)
      } catch {
        if (alive) setStatus('offline')
      }
    }
    check()
    // Re-check on a slow timer so the pill tracks the backend without hammering it.
    const id = setInterval(check, 30000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [])

  const online = status === 'online'

  return (
    <header className="flex items-center justify-between border-b border-ink-800 bg-ink-900/60 px-6 py-4">
      <h1 className="text-lg font-semibold text-slate-100">{titleFor(location.pathname)}</h1>

      <div className="flex items-center gap-3">
        <Link
          to="/settings"
          className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
            online
              ? 'border-accent/30 bg-accent/10 text-accent'
              : status === 'offline'
                ? 'border-red-500/30 bg-red-500/10 text-red-400'
                : 'border-ink-700 bg-ink-800 text-slate-400'
          }`}
        >
          {online ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
          {online
            ? `Backend online · ${meta?.ai_provider || 'unknown provider'}`
            : status === 'offline'
              ? 'Backend offline'
              : 'Checking backend…'}
        </Link>
      </div>
    </header>
  )
}
