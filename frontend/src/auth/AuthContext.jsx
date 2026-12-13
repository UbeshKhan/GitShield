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

function profileFromSession(session) {
  const user = session?.user
  if (!user) return null
  const meta = user.user_metadata || {}
  const name = meta.name || meta.full_name || user.email?.split('@')[0] || 'Account'
  return { id: user.id, email: user.email, name }
}

function friendlyAuthError(error) {
  const message = error?.message || 'Authentication failed.'
  if (/already registered|already exists/i.test(message)) {
    return 'An account with this email already exists.'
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
      const { data, error } = await supabase.auth.signUp({
        email: email.trim(),
        password,
        options: { data: { name: name.trim() } },
      })
      if (error) throw new Error(friendlyAuthError(error))
      if (!data.session) {
        // Email confirmation is enabled in the Supabase project.
        return { needsConfirmation: true, user: null }
      }
      return applySession(data.session)
    },
    [applySession],
  )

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
      signOut,
      refresh,
      getAccessToken,
      api,
    }),
    [state, signIn, signUp, signOut, refresh, getAccessToken],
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
