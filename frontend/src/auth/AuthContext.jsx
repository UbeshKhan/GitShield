import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, setAuthToken } from '../services/api.js'
import { isSupabaseConfigured, supabase } from '../services/supabase.js'

/**
 * Supabase Auth session state.
 *
 * Supabase owns passwords, sessions and token refresh. This provider keeps the
 * current access token for API calls and the public profile for the UI. No
 * password is stored here; the token lives only in memory (the Supabase client
 * persists the refresh token in its own storage).
 */
const AuthContext = createContext(null)

export const DUPLICATE_ACCOUNT_MESSAGE =
  'An account with this email already exists. Please sign in instead.'

function profileFromSession(session) {
  const user = session?.user
  if (!user) return null
  const meta = user.user_metadata || {}
  const name = meta.name || meta.full_name || user.email?.split('@')[0] || 'Account'
  return { id: user.id, email: user.email, name }
}

function friendlyAuthError(error) {
  const message = error?.message || 'Authentication failed.'
  if (/already registered|already exists|already been registered/i.test(message)) {
    return DUPLICATE_ACCOUNT_MESSAGE
  }
  if (/invalid login credentials/i.test(message)) {
    return 'Invalid email or password.'
  }
  if (/email not confirmed/i.test(message)) {
    return 'Confirm your email address before signing in.'
  }
  return message
}

export function AuthProvider({ children }) {
  const [state, setState] = useState({
    status: isSupabaseConfigured ? 'checking' : 'error',
    authenticated: false,
    user: null,
    session: null,
    error: isSupabaseConfigured
      ? null
      : 'Supabase is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY.',
  })

  const applySession = useCallback((session) => {
    setAuthToken(session?.access_token || null)
    setState({
      status: 'ready',
      authenticated: Boolean(session?.user),
      user: profileFromSession(session),
      session: session || null,
      error: null,
    })
    return session || null
  }, [])

  const refresh = useCallback(async () => {
    if (!supabase) return null
    try {
      // getSession refreshes an expired access token when possible.
      const { data, error } = await supabase.auth.getSession()
      if (error) throw error
      return applySession(data.session)
    } catch (err) {
      setState({
        status: 'error',
        authenticated: false,
        user: null,
        session: null,
        error: err?.message || 'Could not restore the session.',
      })
      return null
    }
  }, [applySession])

  useEffect(() => {
    if (!supabase) return undefined
    let alive = true

    refresh()

    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!alive) return
      applySession(session)
    })

    // A periodic refresh keeps long-lived tabs usable.
    const timer = setInterval(() => {
      if (alive) refresh()
    }, 15 * 60 * 1000)

    return () => {
      alive = false
      clearInterval(timer)
      data?.subscription?.unsubscribe?.()
    }
  }, [applySession, refresh])

  const signIn = useCallback(
    async (email, password) => {
      if (!supabase) throw new Error('Supabase is not configured.')
      const { data, error } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      })
      if (error) throw new Error(friendlyAuthError(error))
      return applySession(data.session)
    },
    [applySession],
  )

  const signUp = useCallback(
    async ({ name, email, password }) => {
      if (!supabase) throw new Error('Supabase is not configured.')
      const cleanEmail = email.trim()
      const { data, error } = await supabase.auth.signUp({
        email: cleanEmail,
        password,
        options: { data: { name: name.trim() } },
      })
      if (error) throw new Error(friendlyAuthError(error))

      const user = data?.user || null
      // Supabase hides an existing account: it returns a user with no
      // identities and no session instead of an error, so the caller must not
      // report success. The same answer covers verified and unverified
      // accounts; the signup page offers a resend flow for the unverified one.
      if (user && Array.isArray(user.identities) && user.identities.length === 0) {
        return { status: 'duplicate', email: cleanEmail, user: null }
      }

      if (!data.session) {
        // Email confirmation is enabled in the Supabase project: a new account
        // was created and needs the confirmation link.
        return { status: 'confirmation-required', email: cleanEmail, user }
      }
      applySession(data.session)
      return { status: 'signed-in', email: cleanEmail, session: data.session }
    },
    [applySession],
  )

  const resendConfirmation = useCallback(async (email) => {
    if (!supabase) throw new Error('Supabase is not configured.')
    const { error } = await supabase.auth.resend({ type: 'signup', email: email.trim() })
    if (error) {
      const message = error.message || ''
      // A verified account has nothing to resend.
      if (/already confirmed|already been confirmed|already verified/i.test(message)) {
        return { status: 'already-confirmed', email: email.trim() }
      }
      throw new Error(message || 'Could not send the verification email. Try again.')
    }
    return { status: 'sent', email: email.trim() }
  }, [])

  const signOut = useCallback(async () => {
    try {
      if (supabase) await supabase.auth.signOut()
    } finally {
      setAuthToken(null)
      setState({ status: 'ready', authenticated: false, user: null, session: null, error: null })
    }
  }, [])

  const getAccessToken = useCallback(async () => {
    if (!supabase) return null
    const { data } = await supabase.auth.getSession()
    return data?.session?.access_token || null
  }, [])

  const value = useMemo(
    () => ({
      ...state,
      signIn,
      signUp,
      resendConfirmation,
      signOut,
      refresh,
      getAccessToken,
      api,
    }),
    [state, signIn, signUp, resendConfirmation, signOut, refresh, getAccessToken],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider')
  }
  return ctx
}
