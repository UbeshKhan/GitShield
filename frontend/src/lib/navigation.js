// One place that maps a route to the header title, breadcrumb group and hint.
// The sidebar, header and page headings all read from here so they cannot drift.

export const ROUTES = [
  {
    match: (p) => p === '/dashboard',
    title: 'Dashboard',
    group: 'Overview',
    hint: 'Security posture and recent activity',
  },
  {
    match: (p) => p === '/analysis/new',
    title: 'Analyze Repository',
    group: 'Repository analysis',
    hint: 'Start a new scan',
  },
  {
    match: (p) => p.startsWith('/analysis/'),
    title: 'Analysis Progress',
    group: 'Repository analysis',
    hint: 'Live run status',
  },
  {
    match: (p) => p === '/findings',
    title: 'Findings',
    group: 'Repository analysis',
    hint: 'Triage the findings of a report',
  },
  {
    match: (p) => p === '/reports',
    title: 'Reports',
    group: 'Repository analysis',
    hint: 'Every stored analysis report',
  },
  {
    match: (p) => p === '/log-security',
    title: 'Log Security',
    group: 'LogGuard',
    hint: 'Pipeline monitoring',
  },
  {
    match: (p) => p === '/connections',
    title: 'Connections',
    group: 'Workspace',
    hint: 'Backend and integration status',
  },
  {
    match: (p) => p === '/settings',
    title: 'Settings',
    group: 'Workspace',
    hint: 'AI provider configuration',
  },
]

export function routeMetaFor(pathname) {
  return (
    ROUTES.find((route) => route.match(pathname)) || {
      title: 'GitShield',
      group: 'Workspace',
      hint: '',
    }
  )
}