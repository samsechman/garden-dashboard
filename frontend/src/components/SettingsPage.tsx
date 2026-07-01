import { useState, useEffect, type FormEvent } from 'react'
import { getSettings, patchSettings, VALID_ZONES, type SettingsData } from '../api/settings'
import { ApiError } from '../api/client'

interface Props {
  onLogout: () => void
  onNavigate: (page: 'dashboard' | 'garden' | 'garden-map' | 'settings') => void
}

export default function SettingsPage({ onLogout, onNavigate }: Props) {
  const [data, setData] = useState<SettingsData | null>(null)
  const [zone, setZone] = useState('6a')
  const [location, setLocation] = useState('')
  // newApiKey holds what the user types; empty = don't change the stored key
  const [newApiKey, setNewApiKey] = useState('')
  const [clearingKey, setClearingKey] = useState(false)
  const [status, setStatus] = useState<{ kind: 'ok' | 'err'; msg: string } | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    getSettings()
      .then(s => {
        setData(s)
        setZone(s.zone)
        setLocation(s.location ?? '')
        setLoading(false)
      })
      .catch(() => {
        setStatus({ kind: 'err', msg: 'Could not load settings. Please try again.' })
        setLoading(false)
      })
  }, [])

  async function handleSave(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setStatus(null)

    const patch: Record<string, string> = { zone }
    // Always send location so the user can clear it by leaving it blank
    patch.location = location.trim()
    if (clearingKey) {
      patch.api_key = ''
    } else if (newApiKey.trim()) {
      patch.api_key = newApiKey.trim()
    }

    try {
      const updated = await patchSettings(patch)
      setData(updated)
      setZone(updated.zone)
      setLocation(updated.location ?? '')
      setNewApiKey('')
      setClearingKey(false)
      setStatus({ kind: 'ok', msg: 'Settings saved.' })
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Failed to save. Please try again.'
      setStatus({ kind: 'err', msg })
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return <div className="page-center"><p>Loading…</p></div>
  }

  return (
    <div className="page">
      <header className="topbar">
        <span className="topbar-title">🌱 Garden Dashboard</span>
        <nav style={{ display: 'flex', gap: '.5rem', alignItems: 'center' }}>
          <button className="btn-ghost" onClick={() => onNavigate('dashboard')}>Dashboard</button>
          <button className="btn-ghost" onClick={() => onNavigate('garden')}>Garden</button>
          <button className="btn-ghost" onClick={() => onNavigate('garden-map')}>Garden Map</button>
          <button className="btn-ghost" onClick={onLogout}>Sign out</button>
        </nav>
      </header>

      <main className="content">
        <h1>Account Settings</h1>
        {data && <p className="hint">Signed in as <strong>{data.username}</strong></p>}

        <form onSubmit={handleSave} className="stack" noValidate>
          {status && (
            <p
              className={`msg ${status.kind === 'ok' ? 'msg-ok' : 'msg-error'}`}
              role={status.kind === 'err' ? 'alert' : 'status'}
            >
              {status.msg}
            </p>
          )}

          {/* ── Zone ───────────────────────────────────────────────────── */}
          <section className="card">
            <h2>Hardiness Zone</h2>
            <p className="hint">
              All frost alerts, planting windows, and plant recommendations
              use your selected zone. Westborough, MA is Zone&nbsp;6a.
            </p>
            <label className="field">
              <span>USDA Zone</span>
              <select value={zone} onChange={e => setZone(e.target.value)} disabled={saving}>
                {VALID_ZONES.map(z => (
                  <option key={z} value={z}>{z}</option>
                ))}
              </select>
            </label>
          </section>

          {/* ── Location ───────────────────────────────────────────────── */}
          <section className="card">
            <h2>Location</h2>
            <p className="hint">
              City and state (or country) used to fetch weather data, e.g.{' '}
              <em>Westborough, MA</em> or <em>London, GB</em>. Leave blank to
              disable weather.
            </p>
            <label className="field">
              <span>City / Region</span>
              <input
                type="text"
                value={location}
                onChange={e => setLocation(e.target.value)}
                placeholder="e.g. Westborough, MA"
                maxLength={200}
                disabled={saving}
              />
            </label>
          </section>

          {/* ── OpenWeatherMap API key ──────────────────────────────────── */}
          <section className="card">
            <h2>OpenWeatherMap API Key</h2>
            <p className="hint">
              <strong>Optional.</strong> Your personal{' '}
              <a
                href="https://openweathermap.org/api"
                target="_blank"
                rel="noopener noreferrer"
              >
                OpenWeatherMap
              </a>{' '}
              API key for weather data. If left blank, the server default is
              used when one is configured. The key is stored encrypted and
              is&nbsp;<strong>never displayed after saving</strong>.
            </p>

            {data?.has_api_key && !clearingKey ? (
              <div className="api-key-saved">
                <span className="api-key-mask" aria-label="API key is saved">
                  ●●●●●●●●●●●● key saved
                </span>
                <button
                  type="button"
                  className="btn-danger-ghost"
                  onClick={() => setClearingKey(true)}
                  disabled={saving}
                >
                  Remove key
                </button>
              </div>
            ) : (
              <div className="stack-sm">
                {clearingKey && (
                  <p className="msg msg-warn">
                    The stored key will be removed on save. Enter a new key
                    below, or cancel to keep the existing key.
                  </p>
                )}
                <label className="field">
                  <span>{clearingKey ? 'New key (optional)' : 'New API key'}</span>
                  <input
                    type="password"
                    value={newApiKey}
                    onChange={e => setNewApiKey(e.target.value)}
                    placeholder="Paste your OpenWeatherMap API key"
                    autoComplete="off"
                    disabled={saving}
                  />
                </label>
                {clearingKey && (
                  <button
                    type="button"
                    className="btn-ghost"
                    onClick={() => { setClearingKey(false); setNewApiKey('') }}
                    disabled={saving}
                  >
                    Cancel — keep existing key
                  </button>
                )}
              </div>
            )}
          </section>

          <button type="submit" className="btn-primary" disabled={saving}>
            {saving ? 'Saving…' : 'Save settings'}
          </button>
        </form>
      </main>
    </div>
  )
}
