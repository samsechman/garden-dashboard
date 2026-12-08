import { useState, type FormEvent } from 'react'
import { login, type User } from '../api/auth'
import { ApiError } from '../api/client'
import LeafIcon from './LeafIcon'

interface Props {
  onLogin: (user: User) => void
  onRegister: () => void
  prefillUsername?: string
  successMessage?: string
}

export default function LoginPage({ onLogin, onRegister, prefillUsername, successMessage }: Props) {
  const [username, setUsername] = useState(prefillUsername ?? '')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const user = await login(username, password)
      onLogin(user)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-page">
      <div className="card auth-card">
        <h1 className="auth-title">
          <LeafIcon />
          Garden Dashboard
        </h1>
        <form onSubmit={handleSubmit} className="stack">
          {successMessage && <p className="msg msg-ok" role="status">{successMessage}</p>}
          {error && <p className="msg msg-error" role="alert">{error}</p>}
          <label className="field">
            <span>Username</span>
            <input
              type="text"
              value={username}
              onChange={e => setUsername(e.target.value)}
              autoComplete="username"
              required
              disabled={busy}
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              autoComplete="current-password"
              required
              disabled={busy}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={busy}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <p className="auth-switch">
          Don't have an account?{' '}
          <button type="button" className="link-btn" onClick={onRegister} disabled={busy}>
            Create one
          </button>
        </p>
      </div>
    </div>
  )
}
