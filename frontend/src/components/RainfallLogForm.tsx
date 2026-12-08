import { useState } from 'react'
import { submitRainfall } from '../api/rainfall'
import { ApiError } from '../api/client'

interface Props {
  bedId: number
  /** The bed's name, for the Log button's accessible name. */
  bedName: string
  onLogged: () => void
}

function nowLocalInputValue(): string {
  const d = new Date()
  d.setSeconds(0, 0)
  const tzOffsetMs = d.getTimezoneOffset() * 60000
  return new Date(d.getTime() - tzOffsetMs).toISOString().slice(0, 16)
}

export default function RainfallLogForm({ bedId, bedName, onLogged }: Props) {
  const [logging, setLogging] = useState(false)
  const [amount, setAmount] = useState('')
  const [loggedAt, setLoggedAt] = useState(nowLocalInputValue())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)

  async function handleSubmit() {
    setError(null)

    const trimmed = amount.trim()
    const parsed = Number(trimmed)
    if (trimmed === '' || !Number.isFinite(parsed) || parsed < 0) {
      setError('Enter a non-negative number of inches.')
      return
    }

    let loggedAtIso: string | undefined
    if (loggedAt.trim() !== '') {
      const dt = new Date(loggedAt)
      if (isNaN(dt.getTime())) {
        setError('Enter a valid date/time.')
        return
      }
      if (dt.getTime() > Date.now()) {
        setError('Date/time cannot be in the future.')
        return
      }
      loggedAtIso = dt.toISOString()
    }

    setBusy(true)
    try {
      await submitRainfall(bedId, { rainfall_in: parsed, logged_at: loggedAtIso })
      setAmount('')
      setLoggedAt(nowLocalInputValue())
      setSuccess(true)
      setLogging(false)
      onLogged()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to log rainfall.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="dash-rainfall">
      <div className="dash-rainfall-row">
        <span className="rainfall-label">Log rainfall</span>
        {success && !logging && <span className="rainfall-success">
            <svg
              className="rainfall-success-icon"
              viewBox="0 0 24 24"
              width="14"
              height="14"
              fill="none"
              stroke="currentColor"
              strokeWidth={2.5}
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M5 12.5l4.5 4.5L19 7" />
            </svg>
            Logged
          </span>}
        <button
          type="button"
          className="btn-ghost rainfall-log-btn"
          onClick={() => {
            if (!logging) setLoggedAt(nowLocalInputValue())
            setLogging(l => !l)
            setError(null)
            setSuccess(false)
          }}
          disabled={busy}
          aria-label={logging ? `Cancel rainfall log for ${bedName}` : `Log rainfall for ${bedName}`}
        >
          {logging ? 'Cancel' : 'Log'}
        </button>
      </div>
      {logging && (
        <div className="rainfall-form">
          <div className="rainfall-form-row">
            <label className="field rainfall-field-amount">
              <span>Inches</span>
              <input
                type="number"
                step="0.01"
                min="0"
                value={amount}
                onChange={e => setAmount(e.target.value)}
                disabled={busy}
                required
                placeholder="0.00"
              />
            </label>
            <label className="field rainfall-field-datetime">
              <span>When</span>
              <input
                type="datetime-local"
                value={loggedAt}
                onChange={e => setLoggedAt(e.target.value)}
                disabled={busy}
              />
            </label>
          </div>
          {error && (
            <p className="msg msg-error msg-compact" role="alert">
              {error}
            </p>
          )}
          <button
            type="button"
            className="btn-primary"
            onClick={handleSubmit}
            disabled={busy}
          >
            {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      )}
    </div>
  )
}
