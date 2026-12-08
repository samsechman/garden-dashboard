import { useState, type FormEvent } from 'react'
import { register } from '../api/auth'
import { ApiError } from '../api/client'
import LeafIcon from './LeafIcon'

interface Props {
  onBack: () => void
  onRegistered: (username: string) => void
}

export default function RegisterPage({ onBack, onRegistered }: Props) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (password !== confirm) {
      setError('Passwords do not match.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await register(username.trim(), password)
      onRegistered(username.trim())
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Registration failed.')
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
            <span className="field-hint">3–50 characters; letters, numbers, _ and - only</span>
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              autoComplete="new-password"
              required
              disabled={busy}
            />
            <span className="field-hint">8–128 characters</span>
          </label>
          <label className="field">
            <span>Confirm password</span>
            <input
              type="password"
              value={confirm}
              onChange={e => setConfirm(e.target.value)}
              autoComplete="new-password"
              required
              disabled={busy}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={busy || !username.trim() || !password || !confirm}>
            {busy ? 'Creating account…' : 'Create account'}
          </button>
        </form>
        <p className="auth-switch">
          Already have an account?{' '}
          <button type="button" className="link-btn" onClick={onBack} disabled={busy}>
            Sign in
          </button>
        </p>
      </div>
    </div>
  )
}
