/**
 * Route smoke test for the application shell.
 *
 * Only the API calls are stubbed. The real pages and the real shell render, so
 * this test catches a route that stops rendering, a missing page heading, or
 * old testing branding that comes back into the navigation.
 */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.jsx'
import { AuthProvider } from './auth/AuthContext.jsx'
import * as api from './services/api.js'
import * as logguardApi from './features/log-security/services/api'

const supa = vi.hoisted(() => {
  const state = { session: null, listener: null }
  const makeSession = (id, name, email) => ({
    access_token: 'test-access-token',
    user: { id, email, user_metadata: { name } },
  })
  const client = {
    auth: {
      getSession: vi.fn(async () => ({ data: { session: state.session }, error: null })),
      onAuthStateChange: vi.fn((cb) => {
        state.listener = cb
        return { data: { subscription: { unsubscribe: vi.fn() } } }
      }),
      signInWithPassword: vi.fn(),
      signUp: vi.fn(),
      resend: vi.fn(),
      signOut: vi.fn(async () => ({ error: null })),
      refreshSession: vi.fn(async () => ({ data: { session: state.session }, error: null })),
    },
  }
  return { state, client, makeSession }
})

vi.mock('./services/supabase.js', () => ({
  isSupabaseConfigured: true,
  supabase: supa.client,
}))

vi.mock('./services/api.js', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    api: {
      health: vi.fn(),
      meta: vi.fn(),
      startAnalysis: vi.fn(),
      getAnalysis: vi.fn(),
      listReports: vi.fn(),
      getReport: vi.fn(),
      me: vi.fn(),
      getSettings: vi.fn(),
    },
  }
})

vi.mock('./features/log-security/services/api', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    getDashboardSummary: vi.fn(),
    getPipelines: vi.fn(),
    getIncidents: vi.fn(),
    getIncident: vi.fn(),
    getPipelineHealth: vi.fn(),
    getPipelineDiscrepancies: vi.fn(),
    getCollectors: vi.fn(),
    runSimulation: vi.fn(),
  }
})

const REPORT = {
  id: 'r1',
  repository: 'owner/repo',
  branch: 'main',
  generated_at: '2026-12-13T10:00:00.000Z',
  ai_provider: 'mock',
  total_findings: 2,
  top_severity: 'high',
}

const FULL_REPORT = {
  ...REPORT,
  summary: { by_severity: { critical: 0, high: 1, medium: 1, low: 0, info: 0 }, top_severity: 'high' },
  summary_text: 'Two findings were reported.',
  recommendations: ['Rotate the leaked credential.'],
  findings: [
    {
      id: 'f1',
      title: 'Hardcoded credential',
      severity: 'high',
      category: 'security',
      file_path: 'app/config.py',
      line_number: 12,
      description: 'A secret is stored in source.',
      suggested_fix: 'Read the value from the environment.',
      confidence: 0.9,
      detection_source: 'scanner',
    },
  ],
}

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  api.api.health.mockResolvedValue({ status: 'ok', version: '1.0.0', database_ok: true })
  api.api.meta.mockResolvedValue({ ai_provider: 'mock', ai_model: 'mock-1' })
  api.api.listReports.mockResolvedValue([REPORT])
  api.api.getReport.mockResolvedValue(FULL_REPORT)
  supa.state.session = supa.makeSession('u1', 'Test User', 'tester@example.com')
  supa.client.auth.signInWithPassword.mockResolvedValue({
    data: { session: supa.makeSession('u1', 'Test User', 'tester@example.com') },
    error: null,
  })
  supa.client.auth.signUp.mockResolvedValue({
    data: { session: supa.makeSession('u2', 'New User', 'new@example.com'), user: null },
    error: null,
  })
  supa.client.auth.resend.mockResolvedValue({ data: {}, error: null })
  api.api.getSettings.mockResolvedValue({
    ai_provider: 'mock',
    ai_model: 'mock-1',
    gemini_configured: false,
    groq_configured: false,
    adaption_configured: false,
    effective_provider: 'mock',
  })
  api.api.getAnalysis.mockResolvedValue({
    id: 'run-1',
    owner: 'owner',
    name: 'repo',
    branch: 'main',
    status: 'completed',
    report_id: 'r1',
    started_at: '2026-12-13T10:00:00.000Z',
    finished_at: '2026-12-13T10:00:20.000Z',
  })

  logguardApi.getDashboardSummary.mockResolvedValue({
    total_incidents: 1,
    open_incidents: 1,
    high_priority: 0,
    last_update: 'now',
  })
  logguardApi.getPipelines.mockResolvedValue([])
  logguardApi.getIncidents.mockResolvedValue([])
  logguardApi.getIncident.mockResolvedValue(null)
  logguardApi.getPipelineHealth.mockResolvedValue({
    pipeline_id: '',
    status: 'unknown',
    last_batch_time: null,
    metrics: {},
  })
  logguardApi.getPipelineDiscrepancies.mockResolvedValue([])
  logguardApi.getCollectors.mockResolvedValue([])
})

describe('application routes', () => {
  it('renders the dashboard with real report data and GitShield branding', async () => {
    renderAt('/dashboard')
    expect(await screen.findByRole('heading', { name: /security operations/i })).toBeInTheDocument()
    expect((await screen.findAllByText('owner/repo')).length).toBeGreaterThan(0)
    // The sidebar header shows only the shield icon, with no wordmark text.
    const sidebarLogo = document.querySelector('.gs-sidebar .brand-logo')
    expect(sidebarLogo).toHaveAttribute('src', '/brand/gitshield-symbol.svg')
    expect(document.querySelector('.gs-sidebar .gs-brand-text')).toBeNull()
    expect(screen.queryByText(/testing dashboard/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/temporary test ui/i)).not.toBeInTheDocument()
  })

  it('renders the analyze repository form', async () => {
    renderAt('/analysis/new')
    expect(await screen.findByRole('heading', { name: /start a repository analysis/i })).toBeInTheDocument()
    expect(screen.getByLabelText(/github repository/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /start analysis/i })).toBeDisabled()
  })

  it('renders the findings page for a report', async () => {
    renderAt('/findings?reportId=r1')
    expect(await screen.findByText('Hardcoded credential')).toBeInTheDocument()
    expect(screen.getByText('app/config.py:12')).toBeInTheDocument()
  })

  it('offers PDF and JSON export for the open report', async () => {
    const user = userEvent.setup()
    renderAt('/findings?reportId=r1')
    await screen.findByText('Hardcoded credential')

    await user.click(screen.getByRole('button', { name: /export report/i }))

    expect(await screen.findByRole('menu', { name: /export report/i })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: /pdf/i })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: /json/i })).toBeInTheDocument()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('renders the reports page', async () => {
    renderAt('/reports')
    expect(await screen.findByRole('heading', { name: 'Reports' })).toBeInTheDocument()
    expect((await screen.findAllByText('owner/repo')).length).toBeGreaterThan(0)
  })

  it('renders the analysis progress page', async () => {
    renderAt('/analysis/run-1')
    expect(await screen.findByRole('heading', { name: /analysis run/i })).toBeInTheDocument()
    expect((await screen.findAllByText('run-1')).length).toBeGreaterThan(0)
  })

  it('renders the log security page', async () => {
    renderAt('/log-security')
    expect(await screen.findByRole('heading', { name: /logs stop arriving/i })).toBeInTheDocument()
    expect(await screen.findByText('Pipeline health')).toBeInTheDocument()
  })

  it('renders the settings page', async () => {
    renderAt('/settings')
    expect(await screen.findByRole('heading', { name: 'Settings' })).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: /ai provider/i })).toBeInTheDocument()
  })

  it('keeps the marketing homepage at the root', async () => {
    renderAt('/')
    expect(
      await screen.findByRole('heading', { name: /security intelligence for every layer/i }),
    ).toBeInTheDocument()
  })

  it('renders the marketing sections with real capabilities and no template branding', async () => {
    renderAt('/')
    expect(await screen.findByText(/know when the logs stop arriving/i)).toBeInTheDocument()
    expect(screen.getByText(/one request\. one report\./i)).toBeInTheDocument()
    expect(screen.getByText(/everything you need to know, answered/i)).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /start scanning/i }).length).toBeGreaterThan(0)

    const pageText = document.body.textContent || ''
    expect(pageText).not.toMatch(/sentinel/i)
    expect(pageText).not.toMatch(/logoipsum/i)
    expect(pageText).not.toMatch(/testing dashboard/i)
  })

  it('shows the 404 page for an unknown route', async () => {
    renderAt('/does-not-exist')
    expect(await screen.findByText('This page does not exist.')).toBeInTheDocument()
  })
})

describe('authentication', () => {
  it('opens the sign-in page directly at /login', async () => {
    supa.state.session = null
    renderAt('/login')
    expect(await screen.findByRole('heading', { name: /sign in to gitshield/i })).toBeInTheDocument()
    expect(screen.getByLabelText(/^email$/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^password$/i)).toBeInTheDocument()
    expect(screen.queryByLabelText(/api auth key/i)).not.toBeInTheDocument()
    expect(screen.queryByText('This page does not exist.')).not.toBeInTheDocument()
  })

  it('links from sign-in to sign-up and back', async () => {
    supa.state.session = null
    renderAt('/login')
    await screen.findByRole('heading', { name: /sign in to gitshield/i })
    expect(screen.getByRole('link', { name: /create an account/i })).toHaveAttribute('href', '/signup')
  })

  it('opens the sign-up page with all four fields', async () => {
    supa.state.session = null
    renderAt('/signup')
    expect(await screen.findByRole('heading', { name: /start with gitshield/i })).toBeInTheDocument()
    expect(screen.getByLabelText(/^name$/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^email$/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^password$/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/confirm password/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /sign in/i })).toHaveAttribute('href', '/login')
  })

  it('redirects an unauthenticated visitor away from /dashboard', async () => {
    supa.state.session = null
    renderAt('/dashboard')
    expect(await screen.findByRole('heading', { name: /sign in to gitshield/i })).toBeInTheDocument()
  })

  it('redirects an authenticated visitor from /login to the dashboard', async () => {
    renderAt('/login')
    expect(await screen.findByRole('heading', { name: /security operations/i })).toBeInTheDocument()
  })

  it('redirects an authenticated visitor from /signup to the dashboard', async () => {
    renderAt('/signup')
    expect(await screen.findByRole('heading', { name: /security operations/i })).toBeInTheDocument()
  })

  it('signs in with email and password and lands on the dashboard', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    renderAt('/login')

    await user.type(await screen.findByLabelText(/^email$/i), 'tester@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(await screen.findByRole('heading', { name: /security operations/i })).toBeInTheDocument()
    expect(supa.client.auth.signInWithPassword).toHaveBeenCalledWith({
      email: 'tester@example.com',
      password: 'correct-horse-9',
    })
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
  })

  it('registers a new account and lands on the dashboard', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    renderAt('/signup')

    await user.type(await screen.findByLabelText(/^name$/i), 'New User')
    await user.type(screen.getByLabelText(/^email$/i), 'new@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.type(screen.getByLabelText(/confirm password/i), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    expect(await screen.findByRole('heading', { name: /security operations/i })).toBeInTheDocument()
    expect(supa.client.auth.signUp).toHaveBeenCalledWith({
      email: 'new@example.com',
      password: 'correct-horse-9',
      options: { data: { name: 'New User' } },
    })
  })

  it('rejects mismatched passwords before calling the backend', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    renderAt('/signup')

    await user.type(await screen.findByLabelText(/^name$/i), 'New User')
    await user.type(screen.getByLabelText(/^email$/i), 'new@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.type(screen.getByLabelText(/confirm password/i), 'different-pass')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/passwords do not match/i)
    expect(supa.client.auth.signUp).not.toHaveBeenCalled()
  })

  it('shows the backend error for invalid credentials', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    supa.client.auth.signInWithPassword.mockResolvedValue({
      data: {},
      error: { message: 'Invalid login credentials' },
    })
    renderAt('/login')

    await user.type(await screen.findByLabelText(/^email$/i), 'tester@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'wrong-password')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid email or password/i)
    expect(screen.getByRole('heading', { name: /sign in to gitshield/i })).toBeInTheDocument()
  })

  it('shows the backend error when the email already exists', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    supa.client.auth.signUp.mockResolvedValue({
      data: {},
      error: { message: 'User already registered' },
    })
    renderAt('/signup')

    await user.type(await screen.findByLabelText(/^name$/i), 'New User')
    await user.type(screen.getByLabelText(/^email$/i), 'new@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.type(screen.getByLabelText(/confirm password/i), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/already exists/i)
  })

  it('shows a green notice, not an error, when confirmation is required for a new email', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    supa.client.auth.signUp.mockResolvedValue({
      data: {
        session: null,
        user: { id: 'u3', email: 'fresh@example.com', identities: [{ id: 'i1' }] },
      },
      error: null,
    })
    renderAt('/signup')

    await user.type(await screen.findByLabelText(/^name$/i), 'Fresh User')
    await user.type(screen.getByLabelText(/^email$/i), 'fresh@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.type(screen.getByLabelText(/confirm password/i), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    const notice = await screen.findByRole('status')
    expect(notice).toHaveClass('gs-auth-success')
    expect(notice).toHaveTextContent(
      'Account created. Check your email to confirm it, then sign in.',
    )
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /security operations/i })).not.toBeInTheDocument()
  })

  it('does not report success when Supabase returns an existing account without identities', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    supa.client.auth.signUp.mockResolvedValue({
      data: { session: null, user: { id: '', email: 'used@example.com', identities: [] } },
      error: null,
    })
    renderAt('/signup')

    await user.type(await screen.findByLabelText(/^name$/i), 'Used User')
    await user.type(screen.getByLabelText(/^email$/i), 'used@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.type(screen.getByLabelText(/confirm password/i), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveClass('gs-auth-error')
    expect(alert).toHaveTextContent(
      'An account with this email already exists. Please sign in instead.',
    )
    expect(screen.queryByText(/account created/i)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /start with gitshield/i })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /security operations/i })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /resend verification email/i })).toBeInTheDocument()
  })

  it('resends the verification email for an existing unverified account', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    supa.client.auth.signUp.mockResolvedValue({
      data: { session: null, user: { id: '', email: 'unverified@example.com', identities: [] } },
      error: null,
    })
    renderAt('/signup')

    await user.type(await screen.findByLabelText(/^name$/i), 'Unverified User')
    await user.type(screen.getByLabelText(/^email$/i), 'unverified@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.type(screen.getByLabelText(/confirm password/i), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    await user.click(await screen.findByRole('button', { name: /resend verification email/i }))

    expect(await screen.findByText(/verification email sent to unverified@example.com/i)).toBeInTheDocument()
    expect(supa.client.auth.resend).toHaveBeenCalledWith({
      type: 'signup',
      email: 'unverified@example.com',
    })
  })

  it('says an existing account is already verified when resend is refused', async () => {
    const user = userEvent.setup()
    supa.state.session = null
    supa.client.auth.signUp.mockResolvedValue({
      data: { session: null, user: { id: '', email: 'verified@example.com', identities: [] } },
      error: null,
    })
    supa.client.auth.resend.mockResolvedValue({
      data: {},
      error: { message: 'User already confirmed' },
    })
    renderAt('/signup')

    await user.type(await screen.findByLabelText(/^name$/i), 'Verified User')
    await user.type(screen.getByLabelText(/^email$/i), 'verified@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-9')
    await user.type(screen.getByLabelText(/confirm password/i), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    await user.click(await screen.findByRole('button', { name: /resend verification email/i }))

    expect(await screen.findByText(/already verified\. Sign in instead\./i)).toBeInTheDocument()
  })

  it('shows the signed-in user name in the header', async () => {
    renderAt('/dashboard')
    await screen.findByRole('heading', { name: /security operations/i })
    expect(screen.getAllByText('Test User').length).toBeGreaterThan(0)
  })

  it('logs out and returns to the sign-in page', async () => {
    const user = userEvent.setup()
    renderAt('/dashboard')
    await screen.findByRole('heading', { name: /security operations/i })

    await user.click(screen.getByRole('button', { name: /log out/i }))

    expect(supa.client.auth.signOut).toHaveBeenCalled()
    expect(await screen.findByRole('heading', { name: /sign in to gitshield/i })).toBeInTheDocument()
  })

  it('shows a Sign in link on the marketing homepage', async () => {
    renderAt('/')
    await screen.findByRole('heading', { name: /security intelligence for every layer/i })
    const links = screen.getAllByRole('link', { name: /sign in/i })
    expect(links.some((link) => link.getAttribute('href') === '/login')).toBe(true)
  })
})
