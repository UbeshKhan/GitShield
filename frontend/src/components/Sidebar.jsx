import { NavLink } from 'react-router-dom'
import {
  Shield,
  LayoutDashboard,
  SearchCode,
  Bug,
  FileText,
  ScrollText,
  Settings,
} from 'lucide-react'

// The left navigation. Active links are highlighted in the accent color.
const ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/analysis/new', label: 'Analyze Repository', icon: SearchCode },
  { to: '/findings', label: 'Findings', icon: Bug },
  { to: '/reports', label: 'Reports', icon: FileText },
  { to: '/log-security', label: 'Log Security', icon: ScrollText },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export default function Sidebar() {
  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-ink-800 bg-ink-900">
      <div className="flex items-center gap-3 px-5 py-5">
        <div className="grid h-9 w-9 place-items-center rounded-lg bg-accent-500 text-ink-950">
          <Shield className="h-5 w-5" />
        </div>
        <div className="leading-tight">
          <p className="font-semibold text-slate-100">GitShield</p>
          <p className="text-[11px] uppercase tracking-wider text-slate-500">Testing dashboard</p>
        </div>
      </div>

      <nav className="flex flex-1 flex-col gap-1 px-3 py-2">
        {ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors ${
                isActive
                  ? 'bg-accent/15 text-accent'
                  : 'text-slate-400 hover:bg-ink-800 hover:text-slate-200'
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            {label}
          </NavLink>
        ))}
      </nav>

      <p className="px-5 py-4 text-[11px] text-slate-600">
        Temporary test UI · no secrets are stored in the browser.
      </p>
    </aside>
  )
}
