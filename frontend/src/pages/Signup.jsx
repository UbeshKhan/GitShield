import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Loader2, ShieldCheck, TriangleAlert, UserPlus } from 'lucide-react'
import { DUPLICATE_ACCOUNT_MESSAGE, useAuth } from '../auth/AuthContext.jsx'
import '../styles/auth.css'

const MIN_PASSWORD = 8

/**
 * Registration page: name, email, password, confirm password.
 *
 * Supabase Auth validates the email, enforces a unique account and hashes the
 * password. If email confirmation is enabled, the user is asked to check inbox.
 */
export default function SignupPage() {
  const { status, authenticated, signUp, resendConfirmation, error: authError } = useAuth()
  const [form, setForm] = useState({ name: '', email: '', password: '', confirm: '' })
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [info, setInfo] = useState(null)
  const [duplicateEmail, setDuplicateEmail] = useState(null)
  const [resending, setResending] = useState(false)
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()

  if (status === 'ready' && authenticated) {
    return <Navigate to="/dashboard" replace />
  }

  function update(field) {
    return (event) => setForm((prev) => ({ ...prev, [field]: event.target.value }))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const name = form.name.trim()
    const email = form.email.trim()
    if (!name) {
      setError('Enter your name.')
      return
    }
    if (!email) {
      setError('Enter your email address.')
      return
    }
    if (form.password.length < MIN_PASSWORD) {
      setError(`Password must be at least ${MIN_PASSWORD} characters.`)
      return
    }
    if (form.password !== form.confirm) {
      setError('The passwords do not match.')
      return
    }

    setLoading(true)
    setError(null)
    setNotice(null)
    setInfo(null)
    setDuplicateEmail(null)
    try {
      const result = await signUp({ name, email, password: form.password })
      if (result?.status === 'duplicate') {
        // Supabase reports an existing account as a user with no identities.
        setError(DUPLICATE_ACCOUNT_MESSAGE)
        setDuplicateEmail(result.email || email)
        return
      }
      if (result?.status === 'confirmation-required') {
        setNotice('Account created. Check your email to confirm it, then sign in.')
        setForm({ name: '', email: '', password: '', confirm: '' })
        return
      }
      if (result?.status === 'signed-in') {
        navigate('/dashboard', { replace: true })
      }
    } catch (err) {
      setError(err?.message || 'Could not create the account. Try again.')
    } finally {
      setLoading(false)
      setForm((prev) => ({ ...prev, password: '', confirm: '' }))
    }
  }

  async function handleResend() {
    if (!duplicateEmail) return
    setResending(true)
    setInfo(null)
    try {
      const result = await resendConfirmation(duplicateEmail)
      if (result?.status === 'already-confirmed') {
        setInfo(`The account for ${duplicateEmail} is already verified. Sign in instead.`)
      } else {
        setInfo(`Verification email sent to ${duplicateEmail}. Check your inbox to confirm it.`)
      }
    } catch (err) {
      setError(err?.message || 'Could not send the verification email. Try again.')
    } finally {
      setResending(false)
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
            <ShieldCheck size={13} aria-hidden="true" /> Create account
          </span>
          <h1 className="gs-auth-title">Start with GitShield</h1>
          <p className="gs-auth-lead">
            Create an account to keep your scans, reports and settings separate
            from other users.
          </p>
        </div>

        {notice && (
          <div className="gs-auth-success" role="status">
            <ShieldCheck size={15} aria-hidden="true" />
            <span>{notice}</span>
          </div>
        )}

        {info && (
          <div className="gs-auth-info" role="status">
            <ShieldCheck size={15} aria-hidden="true" />
            <span>{info}</span>
          </div>
        )}

        {(error || authError) && (
          <div className="gs-auth-error" role="alert">
            <TriangleAlert size={15} aria-hidden="true" />
            <div className="gs-auth-alert-body">
              <span>{error || authError}</span>
              {duplicateEmail && (
                <button
                  type="button"
                  className="gs-auth-inline-action"
                  onClick={handleResend}
                  disabled={resending || loading}
                >
                  {resending ? 'Sending verification email…' : 'Resend verification email'}
                </button>
              )}
            </div>
          </div>
        )}

        <form className="gs-auth-form" onSubmit={handleSubmit} noValidate>
          <div className="gs-field">
            <label className="gs-label" htmlFor="signup-name">
              Name
            </label>
            <input
              id="signup-name"
              name="name"
              type="text"
              className="gs-input"
              value={form.name}
              onChange={update('name')}
              placeholder="Your name"
              autoComplete="name"
              autoFocus
              required
              disabled={loading}
            />
          </div>

          <div className="gs-field">
            <label className="gs-label" htmlFor="signup-email">
              Email
            </label>
            <input
              id="signup-email"
              name="email"
              type="email"
              className="gs-input"
              value={form.email}
              onChange={update('email')}
              placeholder="you@example.com"
              autoComplete="email"
              required
              disabled={loading}
            />
          </div>

          <div className="gs-field">
            <label className="gs-label" htmlFor="signup-password">
              Password
            </label>
            <input
              id="signup-password"
              name="password"
              type="password"
              className="gs-input"
              value={form.password}
              onChange={update('password')}
              placeholder={`At least ${MIN_PASSWORD} characters`}
              autoComplete="new-password"
              required
              disabled={loading}
            />
          </div>

          <div className="gs-field">
            <label className="gs-label" htmlFor="signup-confirm">
              Confirm password
            </label>
            <input
              id="signup-confirm"
              name="confirm"
              type="password"
              className="gs-input"
              value={form.confirm}
              onChange={update('confirm')}
              placeholder="Repeat your password"
              autoComplete="new-password"
              required
              disabled={loading}
            />
          </div>

          <button type="submit" className="gs-btn gs-btn--primary gs-btn--block" disabled={loading}>
            {loading ? (
              <>
                <Loader2 size={13} className="gs-spin" aria-hidden="true" /> Creating account…
              </>
            ) : (
              <>
                <UserPlus size={13} aria-hidden="true" /> Create account
              </>
            )}
          </button>
        </form>

        <p className="gs-auth-switch">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>

        <Link to="/" className="gs-auth-back">
          ← Back to the site
        </Link>
      </div>
    </main>
  )
}
