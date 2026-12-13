import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Loader2, LogIn, ShieldCheck, TriangleAlert } from 'lucide-react'
import { useAuth } from '../auth/AuthContext.jsx'
import '../styles/auth.css'

/**
 * Sign-in page.
 *
 * Supabase Auth verifies the email and password. Only the resulting access
 * token is kept for API calls; the password is never stored by GitShield.
 */
export default function LoginPage() {
  const { status, authenticated, signIn, error: authError } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()

  if (status === 'ready' && authenticated) {
    return <Navigate to="/dashboard" replace />
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (!email.trim() || !password) {
      setError('Enter your email and password.')
      return
    }
    setLoading(true)
    setError(null)
    try {
      await signIn(email.trim(), password)
      navigate('/dashboard', { replace: true })
    } catch (err) {
      setError(err?.message || 'Sign-in failed. Check your email and password.')
    } finally {
      setLoading(false)
      setPassword('')
    }
  }

  return (
    <main className="gs-app gs-auth-page">
      <div className="gs-auth-backdrop" aria-hidden="true" />

      <div className="gs-auth-panel">
        <Link to="/" className="gs-auth-brand" aria-label="GitShield home">
          <span className="gs-brand-mark" aria-hidden="true" />
          <span className="gs-auth-brand-text">
            <span className="gs-auth-brand-name">GitShield</span>
            <span className="gs-auth-brand-sub">Security platform</span>
          </span>
        </Link>

        <div className="gs-auth-head">
          <span className="gs-auth-eyebrow">
            <ShieldCheck size={13} aria-hidden="true" /> Secure sign-in
          </span>
          <h1 className="gs-auth-title">Sign in to GitShield</h1>
          <p className="gs-auth-lead">
            Use the email and password for your GitShield account. Supabase Auth
            keeps the session and refreshes the access token for you.
          </p>
        </div>

        {(error || authError) && (
          <div className="gs-auth-error" role="alert">
            <TriangleAlert size={15} aria-hidden="true" />
            <span>{error || authError}</span>
          </div>
        )}

        <form className="gs-auth-form" onSubmit={handleSubmit} noValidate>
          <div className="gs-field">
            <label className="gs-label" htmlFor="login-email">
              Email
            </label>
            <input
              id="login-email"
              name="email"
              type="email"
              className="gs-input"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@example.com"
              autoComplete="email"
              autoFocus
              required
              disabled={loading}
            />
          </div>

          <div className="gs-field">
            <label className="gs-label" htmlFor="login-password">
              Password
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              className="gs-input"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Enter your password"
              autoComplete="current-password"
              required
              disabled={loading}
            />
          </div>

          <button type="submit" className="gs-btn gs-btn--primary gs-btn--block" disabled={loading}>
            {loading ? (
              <>
                <Loader2 size={13} className="gs-spin" aria-hidden="true" /> Signing in…
              </>
            ) : (
              <>
                <LogIn size={13} aria-hidden="true" /> Sign in
              </>
            )}
          </button>
        </form>

        <p className="gs-auth-switch">
          New to GitShield? <Link to="/signup">Create an account</Link>
        </p>

        <p className="gs-auth-note">
          GitShield never stores your password. The access token is held in
          memory and sent to the backend only as a Bearer token.
        </p>

        <Link to="/" className="gs-auth-back">
          ← Back to the site
        </Link>
      </div>
    </main>
  )
}
