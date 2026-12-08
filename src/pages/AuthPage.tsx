import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useRole } from '../app/RoleContext'
import { authService } from '../services/authService'
import { apiErrorMessage } from '../services/apiClient'
import type { AuthResponse } from '../types/ats'

type AuthMode = 'login' | 'signup' | 'forgot' | 'reset' | 'verify'

function destinationForRole(role: AuthResponse['user']['role']) {
  if (role === 'candidate') return '/candidate/dashboard'
  if (role === 'admin') return '/admin/dashboard'
  if (role === 'interviewer') return '/recruiter/interviews'
  return '/recruiter/dashboard'
}

export function AuthPage({ mode }: { mode: AuthMode }) {
  const navigate = useNavigate()
  const location = useLocation()
  const { setSession } = useRole()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const title = {
    login: 'Welcome back',
    signup: 'Create your candidate account',
    forgot: 'Reset your password',
    reset: 'Choose a new password',
    verify: 'Verify your email',
  }[mode]

  const unsupportedMode = mode === 'forgot' || mode === 'reset' || mode === 'verify'

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    if (unsupportedMode) {
      setError('Password recovery and email verification are not available yet.')
      return
    }

    setBusy(true)
    try {
      const session = mode === 'login'
        ? await authService.login(email, password)
        : await registerFromCareersPortal()
      const user = await authService.saveSession(session)
      setSession(user)
      const requestedPath = (location.state as { from?: string } | null)?.from
      navigate(
        requestedPath?.startsWith('/') ? requestedPath : destinationForRole(user.role),
        { replace: true },
      )
    } catch (requestError) {
      setError(apiErrorMessage(requestError, 'The request could not be completed. Please try again.'))
    } finally {
      setBusy(false)
    }
  }

  const registerFromCareersPortal = async () => {
    const publicSlug = import.meta.env.VITE_PUBLIC_ORGANIZATION_SLUG?.trim()
    if (!publicSlug) {
      throw new Error('Candidate registration is unavailable: configure VITE_PUBLIC_ORGANIZATION_SLUG.')
    }
    return authService.registerCandidate(publicSlug, {
      full_name: fullName,
      email,
      password,
    })
  }

  return (
    <main className="auth-shell">
      <section className="auth-brand">
        <Link className="brand auth-logo" to="/">
          <span className="brand-mark">H</span><span>HireFlow</span>
        </Link>
        <div>
          <p className="eyebrow">Talent operations</p>
          <h1>Hire with clarity.</h1>
          <p>Move every candidate forward with a focused, collaborative hiring workflow.</p>
        </div>
      </section>
      <section className="auth-form-wrap">
        <form className="auth-card" onSubmit={submit}>
          <h2>{title}</h2>
          <p>
            {mode === 'login'
              ? 'Sign in to continue to your workspace.'
              : mode === 'signup'
                ? 'Register from your organization’s careers portal.'
                : 'This account service is not configured yet.'}
          </p>
          {unsupportedMode ? (
            <>
              <div className="inline-error" role="status">
                Password recovery and email verification endpoints are not implemented yet.
              </div>
              <Link className="secondary-button" to="/login">Back to sign in</Link>
            </>
          ) : (
            <>
              {mode === 'signup' && (
                <label>
                  Full name
                  <input
                    autoComplete="name"
                    required
                    value={fullName}
                    onChange={event => setFullName(event.target.value)}
                    placeholder="Alex Kumar"
                  />
                </label>
              )}
              <label>
                Email address
                <input
                  autoComplete="email"
                  required
                  type="email"
                  value={email}
                  onChange={event => setEmail(event.target.value)}
                  placeholder="you@example.com"
                />
              </label>
              <label>
                Password
                <input
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  required
                  type="password"
                  minLength={8}
                  value={password}
                  onChange={event => setPassword(event.target.value)}
                  placeholder="At least 8 characters"
                />
              </label>
              {mode === 'login' && (
                <div className="form-row">
                  <span />
                  <Link to="/forgot-password">Forgot password?</Link>
                </div>
              )}
              {error && <div className="inline-error" role="alert">{error}</div>}
              <button className="primary-button" type="submit" disabled={busy}>
                {busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
              </button>
              {mode === 'login' && (
                <p className="auth-switch">
                  Applying for a role? <Link to="/signup">Create a candidate account</Link>
                </p>
              )}
              {mode === 'signup' && (
                <p className="auth-switch">
                  Already have an account? <Link to="/login">Sign in</Link>
                </p>
              )}
            </>
          )}
        </form>
      </section>
    </main>
  )
}
